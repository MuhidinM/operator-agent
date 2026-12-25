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
        out[m["id"]] = {"id": m["id"], "name": name.strip(), "offer": f"{name.strip()}: {offer.rstrip(') ').strip()}." if offer else name.strip() + ".",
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
_LIMITS = re.compile(r"\b(?:above|over|more than|at least|exceed\w*|up to|at most|below|under|less than|beyond|discounts? of)\s+[$€£]?\s?\d[\d,]*(?:\s*\(\d[\d,]*\s*cents\))?|[$€£]\s?\d[\d,]*(?:\s*\(\d[\d,]*\s*cents\))?\s+(?:or|and)\s+(?:more|less|above|below|up|under|over)\b", re.I)


def size_limit(text) -> int | None:
    """Orders for companies with fewer people than this wait for the owner. "10 people or fewer" is a limit of 11."""
    n = lambda m: next(int(g) if g.isdigit() else _WORDS[g.lower()] for g in m.groups() if g)
    if m := _UP_TO.search(text):
        return n(m) + 1
    return n(m) if (m := _BELOW.search(text)) else None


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
    for k, v in flat.items():
        if isinstance(v, float) and "price" in k:
            out.setdefault("price_cents", int(v if "cent" in k or v >= 50000 else v * 100))
        elif isinstance(v, float) and ("company_size" in k or "min_free" in k or "team_size" in k):
            out.setdefault("min_company_size", int(v))
    if "price_cents" not in out:
        prices = _LIMITS.sub(" ", text)  # "above $10,000 needs my approval" is a limit, not a price
        cents = re.search(r"(\d[\d,]*)\s*cents", prices)
        money = re.search(r"(?:price|pilot|minimum|floor)[^.$€£]{0,80}(?:now|to|is|of|at)?\s*[$€£]\s?(\d[\d,]*)(?!\s*%)", prices, re.I)
        to = re.search(r"(?:\bto\b|\bnow\b|→|->)\s*[$€£]\s?(\d[\d,]*)", prices, re.I)
        if cents:
            out["price_cents"] = int(cents[1].replace(",", ""))
        elif to or money:
            out["price_cents"] = int((to or money)[1].replace(",", "")) * 100
    if "min_company_size" not in out and (m := size_limit(text)) is not None:
        out["min_company_size"] = m
    # said something about company size, or named an amount, that we did not turn into a value: somebody has to read it whole
    out["unread"] = "min_company_size" not in out and bool(re.search(rf"\b\d+\s*{_PEOPLE}|\bsmall(?:er)? (?:companies|firms|teams)\b|\b(?:companies|firms|teams) (?:under|below)\b|{_PEOPLE}[^.]*\bapprov", text, re.I)) \
        or "price_cents" not in out and bool(re.search(r"[$€£]\s?\d", text))
    pid = flat.get("product_id") or flat.get("product") or next(iter(re.findall(r"\bproduct[- ][a-z]\b", text, re.I)), None)
    if pid:
        out["product"] = str(pid).lower().replace(" ", "-")
    return out
