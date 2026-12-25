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
           "book_meeting": "tell", "update_deal": "act", "request_approval": "act", "hand_over": "act", "ask_person": "act", "record_stop": "act",
           "record_inbound": "act", "tell_owner": "act", "owner_policy": "tell", "post": "wait"}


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
_MONEY = {"USD": r"\$|usd|(?:us )?dollars?|bucks", "EUR": r"€|eur(?:os?)?", "GBP": r"£|gbp|pounds?", "CHF": r"chf"}
_CUR = "|".join(_MONEY.values())
_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_ONES |= {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_NW = "|".join(sorted([*_ONES, "hundred", "thousand"], key=len, reverse=True))
_SPOKEN = rf"(?:a )?\b(?:{_NW})(?:(?:[\s-]+| and )(?:{_NW}))*"
_SMALL = "one two three four five six seven eight nine ten".split()


def _n(s):
    return float(re.sub(r"[,\s]", "", s))


def _spoken(s) -> float:
    total = part = 0
    for w in re.findall(r"[a-z]+", s.lower()):
        if w == "hundred":
            part = (part or 1) * 100
        elif w == "thousand":
            total, part = total + (part or 1) * 1000, 0
        else:
            part += _ONES.get(w, 0)
    return float(total + part)


def amounts(text: str, currency=_CUR) -> set[float]:
    text = text.replace("\u00a0", " ")
    out = {_n(m) for m in re.findall(rf"(?:{currency}):?\s?({_NUM})(?![\d.]*k\b)", text, re.I)}
    out |= {_n(m) for m in re.findall(rf"(?<![\d.,])({_NUM})\s?(?:{currency})(?![a-z])", text, re.I)}
    out |= {_n(a) * 1000 for a in re.findall(rf"(?:{currency})\s?(\d+(?:\.\d+)?)k\b", text, re.I)}
    return out | {_spoken(m) for m in re.findall(rf"({_SPOKEN})\s(?:{currency})(?![a-z])", text, re.I)}


def percents(text: str) -> set[float]:
    text = re.sub(r"\b(?:cannot|can't|can not|do not|don't|will not|won't) (?:guarantee|promise)\b(?:(?!\bbut\b|\bmore than\b|\bover\b|\bbeyond\b|\babove\b)[^,.;!?\n])*", " ",
                  text.replace("\u2019", "'"), flags=re.I)  # "we cannot guarantee 60%" promises nothing
    out = {float(m) for m in re.findall(r"(\d+(?:\.\d+)?)\s?(?:%|per ?cent|pct)", text, re.I)}
    return out | {_spoken(m) for m in re.findall(rf"({_SPOKEN})\sper ?cent", text, re.I)}


def day_promises(text: str) -> set[int]:
    pat = r"\b(\d+|" + "|".join(_SMALL) + r")[\s-]+(?:(?:working|business|calendar)[\s-]+)?days?\b(?! a week| per week| of your time)"
    out = {int(m) if m.isdigit() else _ONES[m.lower()] for m in re.findall(pat, text, re.I)}
    if re.search(r"\b(?:in|within|under) (?:a|a single) day\b|\bsingle day\b", text, re.I):
        out.add(1)
    if re.search(r"\bcouple of days\b", text, re.I):
        out.add(2)
    text = re.sub(r"\b(?:cannot|can't|can not|unable to|not able to)\b(?:(?!\bbut\b)[^.;!?\n])*", " ", text.replace("\u2019", "'"), flags=re.I)  # "we cannot do that by tomorrow" promises nothing
    if re.search(r"\b(?:in|within|under) (?:\d+|a few|one|two|twenty-four) ?(?:hours?|hrs?|h)\b|\b(?:by|until) tomorrow\b|\bsame[\s-]day\b|\bovernight\b", text, re.I):
        out.add(0)
    return out


def repeats(text: str, others: list[str], n=5) -> str | None:
    """The first run of n words that also stands in one of the other texts."""
    ws = lambda t: re.findall(r"[\w']+", t.lower())
    seen = {tuple(w[i:i + n]) for w in map(ws, others) for i in range(len(w) - n + 1)}
    w = ws(text)
    return next((" ".join(w[i:i + n]) for i in range(len(w) - n + 1) if tuple(w[i:i + n]) in seen), None)


def taken_from(fact: str, source: str) -> bool:
    """Do most of a fact's longer words stand in the text it is said to come from?"""
    stems = lambda t: {w[:5] for w in re.findall(r"[a-z]{4,}|\d+", t.lower())}
    f = stems(fact)
    return not f or len(f & stems(source)) >= 0.7 * len(f)


def quoted(words: str, source: str) -> bool:
    """Do these words stand in one sentence of the source, in this order? Words between them may be left out, nothing may be added."""
    flat = lambda t: re.findall(r"\w+", t.lower().replace("\\n", " "))
    for sentence in [source, *re.split(r"(?<=[.!?])\s", source)][1:]:
        rest = iter(flat(sentence))
        if flat(words) and all(w in rest for w in flat(words)):
            return True
    return bool(flat(words)) and " ".join(flat(words)) in " ".join(flat(source))


def loose_talk(text: str) -> str | None:
    """Words that have no place in the free slots of a mail. Too strict for whole replies, where "feel free to ask" is fine."""
    m = re.search(r"\b(free|guarantee\w*|discounts?|cheap\w*|half price|today|tomorrow|overnight|same[\s-]day|within \w+ (?:hours?|days?)|in \w+ (?:hours?|days?)"
                  r"|clients? (?:like|such as)|customers? (?:like|such as)|best|zero bugs|no bugs)\b", text, re.I)
    return m and m.group(0)


def text_problems(text: str, product, extra_amounts=()) -> list[str]:
    """What in this text goes beyond the product entry as it is now."""
    known = " ".join(c.text for c in [*product.claims, *product.limits]) + " " + product.terms + " " + product.offer
    ok = {float(product.price), *map(float, extra_amounts)} | amounts(known)
    out = [f"amount {a:g} is not the current price {product.price:g}" for a in sorted(amounts(text) - ok)]
    other = {c: rx for c, rx in _MONEY.items() if c != product.currency}
    out += [f"{a:g} {c}: the price is in {product.currency}" for c, rx in other.items() for a in sorted(amounts(text, rx))]
    out += [f"{p:g}% is not in the product entry" for p in sorted(percents(text) - percents(known))]
    out += [f"{d} days is shorter than the delivery time of {product.delivery_days} days" if product.delivery_days else f"{d} days: the client has given no delivery time"
            for d in sorted(day_promises(text) - day_promises(known)) if product.delivery_days is None or d < product.delivery_days]
    return out


# ---- the checks that rules can name. Each returns a reason when the rule applies to this action, else None.
def _stopped(a, f, p):
    if a["kind"] in OUTBOUND | {"book_meeting", "submit_order", "ask_person"} and f.contact and f.contact["stopped"]:
        return "this contact asked us to stop"


def _unread(a, f, p):
    if a["kind"] in OUTBOUND | {"submit_order"} and f.unread:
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
    if a["kind"] == "submit_order" and a["payload"].get("stale_discount"):
        return a["payload"]["stale_discount"]


def _condition(a, f, p):
    if a["kind"] == "submit_order" and a["payload"].get("condition"):
        return f"someone at this company needs what we do not have: {a['payload']['condition']}"[:300]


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


def _small_company(a, f, p):
    if a["kind"] == "submit_order" and f.contact and f.contact.get("lead") and f.owner.min_company_size and not f.contact.get("size"):
        return f"the size of this company is not known, and the owner decides below {f.owner.min_company_size}"
    if a["kind"] == "submit_order" and f.contact and f.contact.get("size") and f.contact["size"] < f.owner.min_company_size:
        return f"{f.contact['size']} people, and the owner decides below {f.owner.min_company_size}"


def _by_design(a, f, p):
    return None


CHECKS = {"stopped": _stopped, "unread": _unread, "replied": _replied, "price": _price, "discount": _discount, "owner_decides": _large_or_new,
          "claims": _claims, "text": _text, "one_order": _one_order, "limit": _limit, "colleague": _colleague, "small_company": _small_company, "condition": _condition, "by_design": _by_design}


PARAMS = {"owner_decides": {"above"}, "limit": {"max"}}


def decide(action: dict, facts: Facts) -> Decision:
    """action: kind, contact, payload, approved (fingerprint the owner approved), basis (price when the approval was asked)."""
    hits = []
    for r in facts.owner.rules:
        why = CHECKS[r.check](action, facts, r.params)
        if why:
            hits.append(Decision(r.tier, r.id, why, hold=r.check == "unread"))
    if action["kind"] not in DEFAULT:
        hits.append(Decision("wait", "default", f"no rule for {action['kind']}"))
    hits.append(Decision(facts.owner.defaults.get(action["kind"]) or DEFAULT.get(action["kind"], "wait"), "default", "normal for this kind of action"))
    hits.sort(key=lambda d: (ORDER.index(d.tier), d.hold))
    top = hits[0]
    if top.tier == "wait" and action.get("approved"):
        if action["approved"] != fingerprint(action["payload"]):
            return Decision("wait", top.rule, "changed since the owner approved it")
        if action.get("basis") not in (None, facts.current_price):
            return Decision("wait", top.rule, "the price changed since the owner approved it")
        return Decision("tell", top.rule, "approved by the owner")
    return top
