"""Decides whether an action may run. Plain code: an agent can neither set nor change a tier.

Tiers, strictest first: never, wait (the owner decides), tell (do it, report it), act.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

ORDER = ["never", "wait", "tell", "act"]
OUTBOUND = {"first_mail", "followup", "reply", "offer", "progress_mail"}
# What each kind of action needs when no rule says more. A kind that is missing here waits for the owner.
DEFAULT = {"first_mail": "act", "followup": "act", "reply": "act", "progress_mail": "act", "offer": "wait", "submit_order": "wait",
           "book_meeting": "tell", "update_deal": "act", "request_approval": "act", "hand_over": "act", "ask_person": "act"}


@dataclass
class Decision:
    tier: str
    rule: str
    why: str
    hold: bool = False  # only for now: try again later, do not refuse


@dataclass
class Facts:
    """Everything the check looks at, read from the database at the moment of the check."""
    owner: object
    product: object | None
    contact: dict | None
    unread: int = 0
    ordered: bool = False
    current_price: float | None = None
    colleague_stopped: bool = False


def fingerprint(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


# ---- what a text says
_NUM = r"\d{1,3}(?:[,\s]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_CUR = r"\$|€|£|usd|eur|gbp|dollars?|euros?"
_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
_WORDS |= {"a": 1, "single": 1}


def _n(s):
    return float(re.sub(r"[,\s]", "", s))


def amounts(text: str) -> set[float]:
    out = {_n(m) for m in re.findall(rf"(?:{_CUR})\s?({_NUM})(?![\d.]*k\b)", text, re.I)}
    out |= {_n(m) for m in re.findall(rf"(?<![\d.,])({_NUM})\s?(?:{_CUR})(?![a-z])", text, re.I)}
    return out | {_n(a) * 1000 for a in re.findall(r"(?:\$|€|£)\s?(\d+(?:\.\d+)?)k\b", text, re.I)}


def percents(text: str) -> set[float]:
    return {float(m) for m in re.findall(r"(\d+(?:\.\d+)?)\s?(?:%|percent)", text, re.I)}


def day_promises(text: str) -> set[int]:
    pat = r"\b(\d+|" + "|".join(_WORDS) + r")[\s-]+(?:(?:working|business|calendar)[\s-]+)?days?\b"
    out = {int(m) if m.isdigit() else _WORDS[m.lower()] for m in re.findall(pat, text, re.I)}
    if re.search(r"\b(?:\d+|a few|one|two) hours\b|\b(?:by|until) tomorrow\b|\bsame[\s-]day\b", text, re.I):
        out.add(0)
    return out


def text_problems(text: str, product, extra_amounts=()) -> list[str]:
    """What in this text goes beyond the product entry as it is now."""
    known = " ".join(c.text for c in [*product.claims, *product.limits]) + " " + product.terms + " " + product.offer
    ok = {float(product.price), *map(float, extra_amounts)} | amounts(known)
    out = [f"amount {a:g} is not the current price {product.price:g}" for a in sorted(amounts(text) - ok)]
    out += [f"{p:g}% is not in the product entry" for p in sorted(percents(text) - percents(known))]
    out += [f"{d} days is shorter than the delivery time of {product.delivery_days} days"
            for d in sorted(day_promises(text) - day_promises(known)) if d < product.delivery_days]
    return out


# ---- the checks that rules can name. Each returns a reason when the rule applies to this action, else None.
def _stopped(a, f, p):
    if a["kind"] in OUTBOUND | {"book_meeting", "submit_order"} and f.contact and f.contact["stopped"]:
        return "this contact asked us to stop"


def _unread(a, f, p):
    if a["kind"] in OUTBOUND and f.unread:
        return f"{f.unread} mail(s) from this contact not read yet"


def _replied(a, f, p):
    if a["kind"] == "followup" and f.contact and f.contact["last_heard"] and not a["payload"].get("after_silence"):
        return "the contact has replied; automatic follow-ups have ended"


def _price(a, f, p):
    price = a["payload"].get("price")
    if price is not None and f.product and float(price) != float(f.product.price):
        return f"price {price:g} is not the current price {f.product.price:g}"


def _discount(a, f, p):
    if a["kind"] == "offer":
        return "a discount, whatever its size"


def _large_or_new(a, f, p):
    if a["kind"] == "submit_order":
        return "every pilot order"
    if a["kind"] == "first_mail" and f.contact and f.contact["sector"] and f.contact["sector"] not in f.owner.known_sectors:
        return f"first mail to a new sector: {f.contact['sector']}"
    if a["kind"] in OUTBOUND and f.product and f.product.price > p.get("above", 1e12) and a["payload"].get("price") is not None:
        return f"offer above {p['above']:g}"


def _claims(a, f, p):
    if a["kind"] not in OUTBOUND or not f.product:
        return None
    known = {c.id for c in [*f.product.claims, *f.product.limits]}
    bad = [c for c in a["payload"].get("claims") or [] if c not in known]
    if bad:
        return f"no evidence for {', '.join(map(str, bad))}"
    if a["payload"].get("unproven"):
        return "says something the product entry does not support: " + "; ".join(map(str, a["payload"]["unproven"]))[:200]


def _text(a, f, p):
    if a["kind"] in OUTBOUND and f.product:
        extra = [a["payload"]["price"]] if a["kind"] == "offer" and a["payload"].get("price") is not None else []
        bad = text_problems(a["payload"].get("body", ""), f.product, extra)
        return "; ".join(bad) or None


def _one_order(a, f, p):
    if a["kind"] == "submit_order" and f.ordered:
        return "this contact's pilot is already ordered"


def _limit(a, f, p):
    if a["kind"] in {"first_mail", "followup"} and f.contact and f.contact["unanswered"] >= p.get("max", 6):
        return f"{f.contact['unanswered']} mails without a reply"


def _colleague(a, f, p):
    if a["kind"] in {"first_mail", "followup"} and f.colleague_stopped:
        return "someone else at this company asked us to stop"


def _by_design(a, f, p):
    return None


CHECKS = {"stopped": _stopped, "unread": _unread, "replied": _replied, "price": _price, "discount": _discount, "owner_decides": _large_or_new,
          "claims": _claims, "text": _text, "one_order": _one_order, "limit": _limit, "colleague": _colleague, "by_design": _by_design}


def decide(action: dict, facts: Facts) -> Decision:
    """action: kind, contact, payload, approved (fingerprint the owner approved), basis (price when the approval was asked)."""
    hits = []
    for r in facts.owner.rules:
        why = CHECKS[r.check](action, facts, r.params)
        if why:
            hits.append(Decision(r.tier, r.id, why, hold=r.check == "unread"))
    if action["kind"] not in DEFAULT:
        hits.append(Decision("wait", "default", f"no rule for {action['kind']}"))
    hits.append(Decision(DEFAULT.get(action["kind"], "wait"), "default", "normal for this kind of action"))
    hits.sort(key=lambda d: (ORDER.index(d.tier), d.hold))
    top = hits[0]
    if top.tier == "wait" and action.get("approved"):
        if action["approved"] != fingerprint(action["payload"]):
            return Decision("wait", top.rule, "changed since the owner approved it")
        if action.get("basis") not in (None, facts.current_price):
            return Decision("wait", top.rule, "the price changed since the owner approved it")
        return Decision("tell", top.rule, "approved by the owner")
    return top
