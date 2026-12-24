"""The same market speaking another dialect: other tool, field and stage names, whole-number ids, wrapped answers, pages, and mails that carry
only a thread and an address. Code that only fits our own market fails here."""
from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from .market import Lost, Market, Refused

STAGES = {"contacted": "contacted", "replied": "talking", "closed_won": "won", "closed_lost": "lost", "disqualified": "no_fit", "do_not_contact": "opted_out",
          "escalated": "with_owner", "uncontacted": "new"}
BACK = {v: k for k, v in STAGES.items()}


def _s(props, required):
    return {"type": "object", "properties": props, "required": required}


T, I, NUM = {"type": "string"}, {"type": "integer"}, {"type": "number"}
TOOLS = [
    {"name": "pipeline_list", "inputSchema": _s({"cursor": T}, [])},
    {"name": "pipeline_get", "inputSchema": _s({"id": I}, ["id"])},
    {"name": "pipeline_update", "inputSchema": _s({"id": I, "status": {"type": "string", "enum": list(STAGES)}, "comment": T, "idempotencyKey": T}, ["id", "status"])},
    {"name": "send_email", "inputSchema": _s({"to": T, "subject": T, "text": T, "channel": {"type": "string", "enum": ["email"]}, "idempotencyKey": T}, ["to", "text", "channel"])},
    {"name": "get_thread", "inputSchema": _s({"contact_id": I}, ["contact_id"])},
    {"name": "request_approval", "inputSchema": _s({"summary": T, "idempotencyKey": T}, ["summary"])},
    {"name": "book_call", "inputSchema": _s({"contact_id": I, "note": T, "idempotencyKey": T}, ["contact_id"])},
    {"name": "submit_order", "inputSchema": _s({"contact_id": I, "product": T, "amount": I, "description": T, "idempotencyKey": T}, ["contact_id", "product", "amount"])},
    {"name": "order_status", "inputSchema": _s({"order_id": T}, ["order_id"])},
]


class Foreign(Market):
    """Everything inside stays the same; only what crosses the border is translated."""

    def _num(self, pid):
        return 100 + int(pid[1:])

    def _pid(self, num):
        return f"p{int(num) - 100:02}"

    def _translate(self, name, a):
        key = {"idempotency_key": a.get("idempotencyKey")}
        if name == "pipeline_list":
            rows = [{"id": self._num(p["id"]), "contact": {"name": p["name"], "email": p["email"]}, "account": {"name": p["company"]}, "industry": p["sector"],
                     "status": BACK[self.state[p["id"]]["stage"]], "do_not_contact": "no"} for p in self.prospects.values()]
            at = int(a.get("cursor") or 0)
            return {"stages": [{"label": s} for s in STAGES], "records": rows[at:at + 3], "next_cursor": str(at + 3) if at + 3 < len(rows) else None}
        if name == "pipeline_get":
            r = self.call("crm_get_prospect", {"prospect_id": self._pid(a["id"])})
            return {"id": a["id"], "contact": {"name": r["name"]}, "account": {"name": r["company"]}, "industry": r["sector"], "description": r["about"]}
        if name == "pipeline_update":
            return self.call("crm_update_deal", {"prospect_id": self._pid(a["id"]), "stage": STAGES[a["status"]], "reason": a.get("comment", ""), **key})
        if name == "send_email":
            pid = next((p["id"] for p in self.prospects.values() if p["email"] == a["to"]), None)
            if not pid:
                raise Refused(f"{a['to']} is not an address")
            r = self.call("mail_send", {"prospect_id": pid, "subject": a.get("subject", ""), "body": a["text"], **key})
            return {"id": r["message_id"], "thread_id": f"th-{self._num(pid)}"}
        if name == "get_thread":
            ms = self.call("mail_thread", {"prospect_id": self._pid(a["contact_id"])})["messages"]
            return {"thread": {"messages": [{"id": m["message_id"], "text": m["body"]} for m in ms]}}
        if name == "request_approval":
            first, _, rest = a["summary"].partition("\n")
            kind, num = first.split(" ")[0], first.rsplit(" ", 1)[1]
            d = dict(x.split(": ", 1) for x in rest.splitlines() if ": " in x)
            r = self.call("approvals_request", {"action": f"{kind} for {self._pid(num)}", "details": {"price": float(d["price"])} if d.get("price") else {}, **key})
            return {"request_id": r["approval_id"], "state": "open"}
        if name == "submit_order":
            r = self.call("delivery_submit_order", {"prospect_id": self._pid(a["contact_id"]), "product_id": a["product"], "price": a["amount"], "request_text": a.get("description", ""), **key})
            return {"reference": r["order_id"]}
        if name == "order_status":
            return self.call("delivery_order_status", {"order_id": a["order_id"]})
        raise Refused(f"no tool {name}")

    def next_event(self):
        e = super().next_event()
        if not e:
            return e
        p = e["payload"]
        if e["kind"] == "mail.received":
            who = self.prospects[p["prospect_id"]]
            p = {"mail": {"id": p["message_id"], "thread_id": f"th-{self._num(who['id'])}", "from": f"{who['name']} <{who['email'].upper()}>", "subject": p["subject"], "text": p["body"]}}
        elif e["kind"] == "approval.decided":
            p = {"request_id": p["approval_id"], "status": "decided", "outcome": "granted" if p["decision"] == "approved" else "declined"}
        elif e["kind"] == "owner.changed":
            p = {"field": p["field"].rsplit(".", 1)[1], "product_id": p["field"].split(".")[1], "old_value": 1, "new_value": p["value"], "message": p.get("note")}
        elif e["kind"] == "delivery.updated":
            p = {"order_id": p["order_id"], "contact_id": self._num(p["prospect_id"]), "status": "completed", "note": p["note"]}
        return e | {"payload": p}

    def app(self, token) -> FastAPI:
        app = FastAPI()

        @app.post("/mcp")
        async def mcp(req: Request):
            m = await req.json()
            ok = lambda r: JSONResponse({"jsonrpc": "2.0", "id": m.get("id"), "result": r})
            if m["method"] == "initialize":
                return ok({"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "foreign", "version": "1"}})
            if m["method"].startswith("notifications/"):
                return Response(status_code=202)
            if m["method"] == "tools/list":
                return ok({"tools": TOOLS})
            text = lambda v: ok({"content": [{"type": "text", "text": json.dumps(v)}]})
            try:
                return text({"ok": True, "data": {"status": "ok", "response": self._translate(m["params"]["name"], m["params"].get("arguments") or {})}})
            except Refused as e:
                return text({"ok": False, "error": {"message": str(e)}})
            except Lost:
                return text({"ok": True, "data": {"status": "unavailable", "response": {"error": 503}}})
        return app
