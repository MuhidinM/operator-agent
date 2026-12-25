"""A client's own brief (pages of text) -> products, claims, limits and rules our agents and checks can use.

Exact patterns only. A line that fits no pattern is kept as text and shown to a person; nothing is guessed.
"""
from __future__ import annotations

import re

_ITEM = re.compile(r"^\s*[-*]\s*(?P<id>[A-Za-z][\w-]*):\s*(?P<text>.+)$", re.M)
_CENTS = re.compile(r"\((\d[\d,]*)\s*cents\)")
_RULE = re.compile(r"^\s*(R?\d+)[.):]\s+(.+)$", re.M)
_NOT_OFFERED = re.compile(r"\b(?:do not|don't|never)\s+claim\b|\bwe do not (?:hold|offer|have|support)\b", re.I)
_CUR = {"$": "USD", "€": "EUR", "£": "GBP"}


def products(text: str, claims, limits, shared, slots) -> dict[str, dict]:
    out = {}
    for m in _ITEM.finditer(text):
        t = m["text"]
        prices = list(_CENTS.finditer(t))
        if not prices:
            continue
        pilot = re.search(r"pilot price[^()]*\((\d[\d,]*)\s*cents\)", t, re.I)
        cents = int((pilot or prices[0]).group(1).replace(",", ""))
        head, _, rest = t.partition(". ")
        name, _, offer = head.partition("(")
        others = [s.strip() for s in re.split(r"(?<=\.)\s+", _CENTS.sub("", rest)) if s.strip() and not re.match(r"(pilot )?price:", s.strip(), re.I)]
        per = None if pilot else re.search(r"\d\s*/\s?(week|month|quarter|year)\b", t)
        if per:
            others.append(f"The price is per {per[1]}.")
        out[m["id"]] = {"id": m["id"], "name": name.strip(), "offer": f"{name.strip()}: {re.sub(r'\s*(?:->|\u2192)\s*', ', then ', offer).rstrip(') ').strip()}." if offer else name.strip() + ".",
                        "fits": "Companies the client put on this list, with a team that builds and ships software.", "price": cents / 100,
                        "currency": next((c for s, c in _CUR.items() if s in t), "USD"), "delivery_days": None, "claims": claims, "limits": limits,
                        "terms": re.sub(r"\s+([.,])", r"\1", " ".join(others)), "templates": shared, "fixed_slots": slots,
                        "delivery": {"channel": "the client's delivery engine", "role": "submit_order"}}
    return out


def evidence(text: str) -> tuple[list[dict], list[dict]]:
    """Claims by evidence id, and what the client says it does not have."""
    claims, limits = [], []

    def limit(t):
        limits.append({"id": f"L{len(limits) + 1}", "text": t.strip(), "evidence": "the client's evidence page"})
    for m in _ITEM.finditer(text):
        t, _, note = m["text"].partition("NOTE:")
        if re.match(r"ev[-_\w]*$", m["id"], re.I):
            claims.append({"id": m["id"], "text": t.strip(), "evidence": m["id"]})
            if note.strip():
                limit(note)
    for line in _ITEM.sub("", text).splitlines():
        if _NOT_OFFERED.search(line):
            limit(re.sub(r"^\s*do not claim\b", "We do not offer or claim", line.strip(), flags=re.I))
    return claims, limits


def rules(text: str, owner: str) -> list[dict]:
    return [{"id": f"R{m[1].lstrip('R')}", "text": m[2].strip(), "scope": "this client", "owner": owner, "check": "by_design", "tier": "never"} for m in _RULE.finditer(text)]


def read(pages: list[dict]) -> dict:
    """pages: [{id, title, text}]. Each page is used for whatever it holds, whatever it is called."""
    whole = "\n".join(p.get("text", "") for p in pages)
    claims, limits = evidence(_RULE.sub("", whole))
    goal = re.search(r"^\s*GOAL:\s*(.+)$", whole, re.M)
    measure = re.search(r"^\s*MEASURE:\s*(.+)$", whole, re.M)
    notes = re.findall(r"^\s*NOTE:\s*(.+)$", whole, re.M)
    return {"text": whole, "claims": claims, "limits": limits, "goal": goal and goal[1].strip(), "measure": measure and measure[1].strip(), "notes": notes}


_WORDS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)} | {"fifteen": 15, "twenty": 20, "fifty": 50}
_N = r"(\d+|" + "|".join(_WORDS) + r")"
_PEOPLE = r"(?:people|employees|staff|engineers|persons?|heads?|headcount)\b"
_FIRMS = r"(?:companies|company|firms?|teams?|clients?|customers?|accounts?)\b[^.\d]{0,25}"
_BELOW = re.compile(rf"\b(?:under|below|fewer than|less than|smaller than)\s+{_N}\s*{_PEOPLE}|{_FIRMS}\b(?:under|below|smaller than)\s+{_N}\b(?!\s*(?:%|percent|per cent|days?|weeks?|usd|dollars?|cents))", re.I)
_UP_TO = re.compile(rf"\b(?:up to|at most|no more than|a maximum of)\s+{_N}\s*{_PEOPLE}|\b{_N}\s*{_PEOPLE}\s+or\s+(?:fewer|less)|\b{_N}\s+or\s+(?:fewer|less)\s+{_PEOPLE}", re.I)
_LIMITS = re.compile(r"\b(?:above|over|more than|at least|exceed\w*|(?<!go )(?<!goes )(?<!going )(?<!goes back )(?<!moves )(?<!moved )(?<!went )up to|at most|below|under|less than|beyond|discounts? of)\s+[$€£]?\s?\d[\d,]*(?:\s*\(\d[\d,]*\s*cents\))?|[$€£]\s?\d[\d,]*(?:\s*\(\d[\d,]*\s*cents\))?\s+(?:or|and)\s+(?:more|less|above|below|up|under|over)\b", re.I)


_SMALL_TEAMS = re.compile(rf"\b(?:companies|firms|teams|clients|customers|organisations|organizations) (?:of|with) {_N} or (?:fewer|less|smaller)\b", re.I)
_LEAST = re.compile(rf"\bminimum (?:company|team|firm|client) size\b[^.\d]{{0,60}}?\b(?:is|to|at|becomes|of)(?: now)?\s+{_N}\b|\bonly (?:for|to|with) (?:companies|firms|teams|clients|customers) (?:of|with) (?:at least )?{_N}\s*{_PEOPLE}(?: or more| and more| and up)?", re.I)


def size_limit(text) -> int | None:
    """Orders for companies with fewer people than this wait for the owner. "10 people or fewer" is a limit of 11."""
    n = lambda m: next(int(g) if g.isdigit() else _WORDS[g.lower()] for g in m.groups() if g)
    if m := _UP_TO.search(text):
        return n(m) + 1
    if m := _SMALL_TEAMS.search(text):
        return n(m) + 1
    if m := _LEAST.search(text):
        return n(m)
    return n(m) if (m := _BELOW.search(text)) else None


_MONEY = r"(?:usd|us dollars?|dollars?|eur|euros?|gbp|pounds?)\b"
_AMOUNT = rf"(?:[$€£]\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s*(?:{_MONEY}|cents\b))"
_WHOLE = rf"{_AMOUNT}(?:\s*\(\s*{_AMOUNT}\s*\))?"
_OLD = re.compile(rf"\b(?:from|was|were|instead of|not|no longer|(?:old|previous|former|current|earlier)(?:ly)?(?: pilot)?(?: price)?(?: (?:of|is|was))?)\s+(?:at\s+)?{_WHOLE}", re.I)
_OTHER = re.compile(rf"\b(?:plans?|quarterly|monthly|yearly|annual(?:ly)?|weekly|report|fees?|budget)\b|\b(?:per|each|every|an?)\s+(?:month|quarter|year|week)\b|/\s?(?:mo|month|yr|year|week|quarter)\b|\bdiscounts? of\s+{_WHOLE}", re.I)
_BY = re.compile(rf"\b(?:by|up|down|higher|lower|raised?|increased?|reduced?|cut|plus|minus|another|extra)\s+(?:by\s+)?{_WHOLE}", re.I)


def sums(text) -> set[int]:
    """The amounts of money in a text that are neither a limit ("above $10,000") nor the old value ("from $4,000"), in cents."""
    out = set()
    for m in re.findall(_AMOUNT, _OLD.sub(" ", _LIMITS.sub(" ", text)), re.I):
        n = float(re.search(r"\d[\d,]*(?:\.\d+)?", m)[0].rstrip(",").replace(",", ""))
        out.add(round(n if m.lower().endswith("cents") else n * 100))
    return out


def sentences(text) -> list[str]:
    return [s for s in re.split(r"(?<=[.;!?])\s+|\n+", text) if s.strip()]


def changed_by(sentence) -> bool:
    """"Up by $500": the amount is the difference, not the price."""
    return bool(_BY.search(sentence))


def other_price(sentence, own="") -> bool:
    """Is the amount here about something else than the pilot's list price: a plan, a month, a discount, a limit? Words that belong to the product itself do not count."""
    if re.search(r"\bapprov", sentence, re.I) and not re.search(r"\bprices?\b", sentence, re.I):
        return True  # "pilots of $10,000 need my approval"
    return any(re.sub(r"\W+", " ", m[0].lower()).split()[-1][:5] not in own.lower() for m in _OTHER.finditer(sentence))


def list_price(text) -> tuple[int | None, bool]:
    """(the pilot's new list price in cents, is there money we could not place). Only what is plain; the rest is for an agent to read."""
    plain, rest = set(), False
    for s in sentences(text):
        found = sums(s)
        if found and re.search(r"\b(?:price|pilot|product)\b", s, re.I) and not other_price(s) and not _BY.search(s):
            plain |= found
        elif found:
            rest = True
    if len(plain) == 1:
        return plain.pop(), rest
    return None, rest or bool(plain) or bool(re.search(r"\bprices?\b", text, re.I))


def texts(v) -> list[str]:
    """Every piece of text in a message, whatever its shape."""
    if isinstance(v, dict):
        return [t for x in v.values() for t in texts(x)]
    return [t for x in v for t in texts(x)] if isinstance(v, list) else [v] if isinstance(v, str) else []


def change(payload) -> dict:
    """What an owner's message changes: {price_cents, product, min_company_size}. Named fields first, then the words."""
    flat, words = {}, []

    def walk(v, key=""):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, str(k).lower())
        elif isinstance(v, list):
            for x in v:
                walk(x, key)
        elif isinstance(v, str) and not re.fullmatch(r"\d+", v.strip()):
            words.append(v)
            if key in ("product_id", "product"):
                flat[key] = v
        elif v is not None and not isinstance(v, bool):
            flat.setdefault(key, float(v))
    walk(payload)
    text, out = " ".join(words), {}
    prices = [k for k, v in flat.items() if isinstance(v, float) and "price" in k]
    new = [k for k in prices if not re.search(r"old|prev|was|from|former|current|before", k)] or prices
    for k, v in flat.items():
        if k in new:
            out.setdefault("price_cents", int(v if "cent" in k or v >= 50000 else v * 100))
        elif isinstance(v, float) and ("company_size" in k or "min_free" in k or "team_size" in k):
            out.setdefault("min_company_size", int(v))
    lost, out["from_words"] = False, False
    if "price_cents" not in out:
        cents, lost = list_price(text)
        if cents:
            out |= {"price_cents": cents, "from_words": True}
    if "min_company_size" not in out and (m := size_limit(text)) is not None:
        out["min_company_size"] = m
    # said something about company size, or named an amount, that we did not turn into a value: somebody has to read it whole
    out["unread"] = "min_company_size" not in out and bool(re.search(rf"\b\d+\s*{_PEOPLE}|\bsmall(?:er)? (?:companies|firms|teams)\b|\b(?:companies|firms|teams) (?:under|below)\b|{_PEOPLE}[^.]*\bapprov", text, re.I)) \
        or lost
    pid = flat.get("product_id") or flat.get("product") or next(iter(re.findall(r"\bproduct[- ][a-z]\b", text, re.I)), None)
    if pid:
        out["product"] = str(pid).lower().replace(" ", "-")
    return out
