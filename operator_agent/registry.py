"""Owner, products and agents are files. The owner's changes during a run are applied on top, at the moment of reading."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

HERE = Path(__file__).resolve().parent.parent / "registry"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelt field is an error, not a silent default


class Rule(Strict):
    id: str
    text: str
    scope: str
    owner: str
    check: str
    tier: str = Field(pattern="^(never|wait|tell|act)$")
    params: dict = {}


class Owner(Strict):
    id: str
    name: str
    goal: dict
    rules: list[Rule]
    known_sectors: list[str]
    followup_after_days: int = Field(ge=1)
    contacts_per_tick: int = Field(ge=0)
    stop_words: list[str]
    person: str | None = None  # the owner as a person, to name in a mail
    sender: str | None = None  # how mails are signed; without it "The sales team of <name>"
    defaults: dict[str, str] = {}  # kinds of action this owner lets us do with more or less freedom than usual
    min_company_size: int = 0  # orders for companies with fewer people wait for the owner
    hand_over_impossible: bool = False  # a wish for something we do not have goes to the owner after we declined it


class Claim(Strict):
    id: str
    text: str
    evidence: str


class Product(Strict):
    id: str
    name: str
    offer: str
    fits: str
    price: float
    currency: str
    delivery_days: int | None  # None: the client has not said, so we may not say either
    claims: list[Claim]
    limits: list[Claim]
    terms: str
    templates: dict[str, str]
    fixed_slots: dict[str, list[str]]  # approved texts for a slot when the agent's text cannot be used
    delivery: dict


class AgentSpec(Strict):
    id: str
    job: str
    instructions: str
    context: list[dict]
    output: dict
    may_propose: list[str]
    max_tokens_out: int = 900


def when(v) -> float:
    """Virtual time as a number; unreadable time counts as oldest."""
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return 0.0


SESSION = {"id": ["id", "product_id", "slug"], "name": ["name", "title"], "offer": ["offer", "description", "summary"], "fits": ["fits", "ideal_customer", "for"],
           "price": ["price", "price_usd", "pilot_price", "amount"], "currency": ["currency"], "delivery_days": ["delivery_days", "working_days", "lead_time_days"],
           "claims": ["claims"], "limits": ["limits", "limitations"], "terms": ["terms"]}


class Registry:
    def __init__(self, store, folder: Path = HERE, owner: str | None = None):
        self.store, self.folder = store, Path(folder)
        read = lambda sub, cls: {m.id: m for m in (cls(**yaml.safe_load(p.read_text(encoding="utf-8"))) for p in sorted((self.folder / sub).glob("*.yaml")))}
        self.owners, self._products, self.agents = read("owners", Owner), read("products", Product), read("agents", AgentSpec)
        shared = yaml.safe_load((self.folder / "templates.yaml").read_text(encoding="utf-8"))
        self.shared_slots = shared.pop("fixed_slots")
        self.shared = shared
        for p in self._products.values():
            p.templates = shared | p.templates
        self.owner_id = owner or next(iter(self.owners))
        self._client = yaml.safe_load((self.folder / "client/owner.yaml").read_text(encoding="utf-8"))
        self.client_templates = yaml.safe_load((self.folder / "client/templates.yaml").read_text(encoding="utf-8"))
        self.client_slots = self.client_templates.pop("fixed_slots")
        self.client_reminders = self.client_templates.pop("reminders")

    def client_owner(self, name, brief, rules) -> dict:
        """An owner entry for this run: the client's written rules as they wrote them, and the checks that keep them."""
        o = self._client | {"name": name, "sender": f"The team at {name}", "goal": {"text": brief["goal"] or "", "measure": brief["measure"] or ""}, "rules": rules + self._client["rules"]}
        return Owner(**o).model_dump()

    # ---- the owner's changes: one row per change, newest virtual time wins, whatever order they arrive in
    def change(self, run_id, field: str, value, virtual_now, event_id):
        self.store.x("insert or ignore into changes(run_id,field,value,virtual_now,event_id) values(?,?,?,?,?)",
                     run_id, field, json.dumps(value), virtual_now, event_id)

    def from_session(self, given) -> tuple[list[Product], list[str]]:
        """The product list a client sends when a run opens: our entries by id or name, changed where they say so, or new ones of theirs."""
        rows = [{"id": k} | (v if isinstance(v, dict) else {"name": v}) for k, v in given.items()] if isinstance(given, dict) else given if isinstance(given, list) else []
        plain = lambda t: re.sub(r"[^a-z0-9]", "", str(t).lower())
        ours = {plain(x) for p in self._products.values() for x in (p.id, p.name)}
        if rows and all(isinstance(g, str) and plain(g) not in ours for g in rows):
            return [], []  # only names we do not know: the client's own pages say what they are (client_market.py)
        out, notes = {}, []
        for g in rows:
            g = g if isinstance(g, dict) else {"id": g}
            v = {ours: next(g[n] for n in names if g.get(n) not in (None, "")) for ours, names in SESSION.items() if any(g.get(n) not in (None, "") for n in names)}
            if isinstance(v.get("price"), dict):
                v |= {"price": v["price"].get("amount"), "currency": v["price"].get("currency") or v.get("currency", "USD")}
            for k in ("claims", "limits"):
                if k in v:
                    v[k] = [c if isinstance(c, dict) and set(c) == {"id", "text", "evidence"} else
                            {"id": f"{k[0].upper()}{n + 1}", "text": str(c.get("text") or c.get("claim") or c) if isinstance(c, dict) else str(c), "evidence": "the client's product list"}
                            for n, c in enumerate(v[k] if isinstance(v[k], list) else [v[k]])]
            known = next((p for p in self._products.values() if plain(p.id) in (plain(v.get("id")), plain(v.get("name"))) or plain(p.name) in (plain(v.get("id")), plain(v.get("name")))), None)
            base = known.model_dump() if known else {"claims": [], "limits": [], "terms": "Agreed in writing before work starts.", "currency": "USD", "fits": v.get("offer"),
                                                     "templates": self.shared, "fixed_slots": self.shared_slots, "delivery": {"channel": "the delivery team", "role": "submit_order"},
                                                     "name": v.get("id")}
            try:
                p = Product(**(base | v | ({"id": str(v.get("id") or v.get("name"))})))
                if p.price <= 0 or p.delivery_days is not None and p.delivery_days <= 0:
                    raise ValueError("price and delivery time must be above zero")
                out[p.id] = p
            except ValueError as e:
                notes.append(f"product {v.get('id') or v.get('name')} in the client's list could not be used: {str(e)[:200]}")
        if rows and not out:
            notes.append("none of the client's products could be read; our own entries are used")
        return list(out.values()), notes

    def _changes(self, run_id) -> dict:
        rows = self.store.q("select * from changes where run_id=?", run_id)
        rows.sort(key=lambda r: (when(r["virtual_now"]), r["id"]))
        return {r["field"]: json.loads(r["value"]) for r in rows}

    def owner(self, run_id) -> Owner:
        r = self.store.one("select owner from runs where run_id=?", run_id)
        o = Owner(**json.loads(r["owner"])) if r and r["owner"] else self.owners[self.owner_id].model_copy()  # entries are replaced, never changed in place
        for f, v in self._changes(run_id).items():
            if f.startswith("rule."):
                o.rules = [r for r in o.rules if r.id != f[5:]] + ([Rule(**v)] if v else [])
            elif f.startswith("owner.") and f[6:] in Owner.model_fields:
                o = Owner(**(o.model_dump() | {f[6:]: v}))  # through the checks again, so "5" becomes 5
        return o

    def products(self, run_id) -> dict[str, Product]:
        """The run's own product list wins over our files."""
        r = self.store.one("select products from runs where run_id=?", run_id)
        base = {p["id"]: Product(**p) for p in json.loads(r["products"])} if r and r["products"] else dict(self._products)
        for f, v in self._changes(run_id).items():
            kind, _, rest = f.partition(".")
            pid, _, field = rest.rpartition(".")
            if kind == "product" and pid in base and field in Product.model_fields:
                base[pid] = Product(**(base[pid].model_dump() | {field: v}))
        return base

    def product_for(self, run_id, contact: dict | None, product_id=None) -> Product | None:
        """The product as it stands for this person: a price the owner approved for them, in writing, holds until a newer offer."""
        ps = self.products(run_id)
        p = ps.get(product_id or (contact or {}).get("product")) or (None if product_id or not contact else next(iter(ps.values())))
        if p and contact and contact["agreed_price"] and contact["agreed_price"] < p.price and p.id == (contact["product"] or p.id):  # not once the list price has fallen below it
            p = p.model_copy(update={"price": contact["agreed_price"]})
        return p

    def valid_change(self, run_id, field: str, value) -> str | None:
        """None when the change can be applied, else what is wrong with it."""
        kind, _, rest = str(field).partition(".")
        try:
            if kind == "product":
                pid, _, f = rest.rpartition(".")
                p = self.products(run_id).get(pid)
                if not p or f not in Product.model_fields:
                    return f"no product or field called {rest}"
                Product(**(p.model_dump() | {f: value}))
                if f in ("price", "delivery_days") and (value is None or float(value) <= 0):
                    return f"{f} must be above zero"
            elif kind == "rule":
                if value:
                    r = Rule(**value)
                    from .policy import CHECKS, PARAMS
                    if r.check not in CHECKS:
                        return f"unknown check {r.check}"
                    allowed = PARAMS.get(r.check, set())
                    if set(r.params) - allowed or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in r.params.values()):
                        return f"check {r.check} takes {sorted(allowed) or 'no params'}, as numbers"
            elif kind == "owner":
                o = self.owner(run_id).model_dump()
                if rest not in o:
                    return f"no owner setting called {rest}"
                Owner(**(o | {rest: value}))
            else:
                return f"cannot change {field}"
        except (ValueError, TypeError) as e:
            return str(e)[:200]
        return None
