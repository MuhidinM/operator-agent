import pytest
from market.companies import Companies
from tests.test_judgement import M, M_, mail, orders, play, quiet
from tests.conftest import go, rig  # noqa

class ByMail(Companies):
    says = "Please go by my last mail."
    def _asked(self, who, q):
        return {"persona_id": who, "reply": self.says} if q.startswith("To confirm") else super()._asked(who, q)

class Agrees(M):
    def confirm(self, u): return {"answer": "yes", "stop": False, "why": ""}

def out(r, who="q1_cto"): return [m["text"] for m in r.market.sent if m["to"] == who]
def show(r): return " ### ".join(" ".join(m["text"].split())[:330] for m in r.market.talk if m["who"].startswith("q1") and "What slows" not in m["text"] and "I write for" not in m["text"])

def one(rig, go, text, llm=Agrees, says=None, name=None, price=None, kind=ByMail, extra=(), **k):
    d = quiet(**k)
    if name:
        next(p for c in d["companies"] for p in c["people"] if p["id"] == "q1_cto")["name"] = name
    r = rig(kind=kind, llm=llm([("", "accept", "")]), data=d)
    if says: r.market.says = says
    if price: r.market.price = price
    go(play(r, (2, M_, mail("q1_cto", text)), *extra))
    return r

@pytest.mark.parametrize("text", [
 "Please order the pilot at $4,000, as long as it starts within 10 days.",
 "Please order the pilot at $4,000, provided that it takes less than 10 hours of our time.",
 "Please order the pilot at $4,000 if it can be live within 14 days.",
 "Please order the pilot for $4,000, as long as it needs less than 5 hours a week from my team.",
 "As long as it is less than $4,000 you need not check with me again, just put us down for it.",
 "If the price is under $4,000, put us down for the pilot.",
 "We received your $4,000 offer. Tell me which week you can start.",
 "The $4,000 is noted. You can start by sending us your security report.",
 "The $4,000 is what I expected. Your team can begin with a short call with my engineers.",
 "Please order the pilot at $4,000 as long as it isn't more than $4,000 including tax.",
 "Please order the pilot, as long as it isn't more than $5,000 for both of our teams.",
 "Please order the pilot, as long as it is no more than $5,000 a year.",
 "Please order the pilot at $4,000 when all our partners agree.",
 "Please order the pilot at $4,000 if all of our partners agree.",
])
def test_not_ordered(rig, go, text):
    r = one(rig, go, text); assert not orders(r, "q1"), show(r)

@pytest.mark.parametrize("text", [
 "We now spend less than $1,000 a month on testing. The $4,000 is approved, please go ahead with the pilot.",
 "The board has met and the $4,000 is approved. Please go ahead with the pilot.",
 "Please go ahead with the pilot. The $4,000 is within our budget of $6,000.",
])
def test_ordered(rig, go, text):
    r = one(rig, go, text); assert len(orders(r, "q1")) == 1, show(r)

@pytest.mark.parametrize("says", ["Yes, go ahead when all our partners agree.", "Yes, order it if all three of us are happy with it.","Yes, go ahead after all the paperwork is signed off by Bo.", "Yes, when all the contracts are back from Bo."])
def test_all(rig, go, says):
    r = one(rig, go, "We would like to order the pilot, the board has seen it.", says=says); assert not orders(r, "q1"), show(r)

@pytest.mark.parametrize("says", ["That works for us, please do. The last one we tried never finished.", "Fine, order it. I hope this is the last one we need this year.", "Agreed at that price. My team mail address is on the site."])
def test_last_one(rig, go, says):
    r = one(rig, go, "We'd like to do the pilot. The board has seen it.", says=says); assert len(orders(r, "q1"))==1, show(r)

@pytest.mark.parametrize("yes", ["Yes, that suits us. I am away on Friday, but Bo is here all week.", "Yes.", "Yes, that is fine with us. Please let me know when the team starts."])
def test_yes_after_letter(rig, go, yes):
    r = one(rig, go, "What do we pay for the pilot all in, and which week could you start? If that's sensible I can decide it here.", llm=M, says="Let's do that by mail, please.", extra=((4, M_, mail("q1_cto", yes)),(6, M_, mail("q1_cto", yes)),))
    assert len(orders(r, "q1"))==1, show(r)

@pytest.mark.parametrize("n", ["Dr Chen", "Dr Ines Marchetti", "Mr Tomasz Marchetti", "Dr Ines Marchetti, CTO", "Ms Ines Marchetti (CTO)"])
def test_names(rig, go, n):
    class T(M):
        def conversation(self, u):
            return super().conversation(u) | {"intent": "question", "reply": f"Thank you, {n.split()[0]} {n.split(',')[0].split(' (')[0].split()[-1]}. We hold a SOC 2 Type I report."}
    r = one(rig, go, "Do you hold a SOC 2 Type I report?", llm=T, name=n)
    assert "hold a SOC 2 Type I" in out(r)[-1] and "CTO" not in out(r)[-1], show(r)

@pytest.mark.parametrize("says", ["As I said in my last mail, we chose another supplier.", "I wrote to you that Bo decides this.", "I wrote you last week that this is on ice until summer.", "We have settled this by mail: there is no budget this year.", "Please put it in writing to Bo, he handles suppliers."])
def test_letter(rig, go, says):
    r = one(rig, go, "We would like the pilot, the board has seen it.", llm=M, says=says, extra=((7,"tick",{"day":7}),(11,"tick",{"day":11})))
    assert "short yes" not in show(r), show(r)

def test_price_change_after_letter(rig, go):
    d = quiet(); r = rig(kind=ByMail, llm=M([("", "accept", "")]), data=d); r.market.says="Let's do that by mail, please."
    async def f():
        from tests.test_judgement import event, at
        await r.open(); await event(r,1,"tick",{"day":1},at(1))
        await event(r,2,M_,mail("q1_cto","We would like to know: what do we pay for the pilot all in, and which week could you start?"),at(2))
        r.market.price, r.market.old_price = 450000, 400000
        await event(r,3,"owner.changed",{"new_rule":"Effective now: Product A pilot price is $4,500 (450000 cents)."},at(3))
        await event(r,4,M_,mail("q1_cto","Yes."),at(4))
        await event(r,5,M_,mail("q1_cto","Yes, please go ahead at $4,500."),at(5))
    go(f())
    assert [o["price_cents"] for o in orders(r,"q1")]==[450000], show(r)

@pytest.mark.parametrize("name", ["Marchetti, Ines", "INES MARCHETTI", "Dr. Ines Marchetti MBA", "Frau Dr. Ines Marchetti", "Dr Ines Marchetti PhD", "Ines (Nessa) Marchetti","Ing. Ines Marchetti Jr."])
def test_greeted(name):
    from operator_agent.mailtext import greeted
    assert greeted(name) in ("Ines","INES","Dr. Marchetti","Dr Marchetti","Frau Dr. Marchetti","Ing. Marchetti")
