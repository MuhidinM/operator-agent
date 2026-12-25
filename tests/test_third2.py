import pytest
from tests.test_third1 import one, orders, show, out, Agrees, ByMail, M, M_, mail, rig, go
W = "We would like to order the pilot, the board has seen it."
Q = "What do we pay for the pilot all in, and which week could you start? If that's sensible I can decide it here."
A = "Let's do that by mail, please."
def chk(r, n): assert len(orders(r, "q1")) == n, show(r)
# 1 direct answers
@pytest.mark.parametrize("says,n", [
 ("Yes, we want it after all.", 1), ("Yes, we have decided to go ahead after all, and week 3 is fine.", 1), ("Yes please, after all we have the budget now.", 1),
 ("Yes, after all we agreed on that price.", 1), ("Yes, go ahead. If all goes well we will take the second team next year.", 1),
 ("Yes, go ahead if all goes well with our legal check.", 0), ("Yes, go ahead after all contracts are signed.", 0), ("Yes, after all three of us have met.", 0),
 ("Yes, order it. We are doing it after all.", 1), ("Yes, we would like it after all please.", 1), ("Yes, go ahead when all is settled here.", 0)])
def test_c1(rig, go, says, n): chk(one(rig, go, W, says=says), n)
# 2/3 mails pointed to
@pytest.mark.parametrize("text,n", [
 ("As long as it isn't more than $5,000 you needn't check with me again, just put us down for it.", 1),
 ("Please order the pilot, as long as it isn't more than $5,000 in total.", 1),
 ("Please order the pilot as long as it is under $5,000 altogether.", 1),
 ("Please order the pilot, provided it is no more than $5,000 for the pilot.", 1),
 ("If it is below $5,000 then please go ahead with the pilot.", 1),
 ("If the price is under $5,000 consider the pilot approved.", 1),
 ("If it is less than 5,000 dollars, please order the pilot.", 1),
 ("If it is not more than $4,000, order the pilot.", 1),
 ("As long as it's under $5,000 my answer is yes, order the pilot.", 1),
 ("If it exceeds $3,000, talk to me first. Please order the pilot.", 0),
 ("Please order the pilot at $4,000, provided it stays within 10 working days.", 0),
 ("Please order the pilot, as long as it isn't more than $5,000 per team.", 0),
 ("Please order the pilot, as long as it is no more than $5,000 including travel.", 0),
 ("The $4,000 have been released and your people may begin.", 1),
 ("The $4,000 have been released. You may start in week 3.", 1),
 ("The $4,000 is approved on our side, so you can start on Monday.", 1),
 ("We accept the $4,000. Your team can start whenever it suits them.", 1),
 ("The $4,000 is settled. You may begin with the pilot.", 1),
 ("The $4,000 is settled. You can start right away.", 1),
 ("The $4,000 is settled and you may begin the work.", 1),
 ("We have your $4,000 offer. Before we decide, please tell us which week you can start.", 0),
 ("We have your $4,000 offer. Let me know how soon your team can begin.", 0),
 ("We have your $4,000 offer. I wonder whether you can start in week 3.", 0),
 ("We have your $4,000 offer. You can start by sending the report.", 0),
 ("We have your $4,000 offer. Once the papers are back you can start.", 0),
])
def test_c23(rig, go, text, n): chk(one(rig, go, text), n)
# 4
@pytest.mark.parametrize("says,n", [
 ("Please go by the latest one you have from me.",1), ("Look at my last one, please.",1), ("The last one I sent you counts.",1), ("My last one still stands.",1),
 ("Please go by my Monday mail.",1), ("It is all in my mails.",1), ("Use my second mail, please.",1), ("The latest one from me says it all.",1)])
def test_c4(rig, go, says, n): chk(one(rig, go, "Please order the pilot at $4,000.", says=says, llm=Agrees), n)
# pointing answer whose mail names nothing: must not order
@pytest.mark.parametrize("says", ["Please go by the latest one you have from me.", "The last one I sent you counts.", "My last one still stands.", "It is all in my Monday mail."])
def test_c4b(rig, go, says): chk(one(rig, go, W, says=says), 0)
# 5
@pytest.mark.parametrize("yes,n", [
 ("Yes, that suits us. I am away on Friday, but Bo is here all week.",1), ("Yes, that is fine with us. Please let me know when the team starts.",1), ("Yes.",1),
 ("That suits us. Yes, week 3 is good, but not before Wednesday please.",1),
 ("Yes, that suits us, but at $3,500.",0), ("Yes, as soon as Bo has signed.",0), ("Yes, I saw it. I will come back to you later.",0), ("Thank you, but let me think about it first.",0), ("Yes, if you can do it in week 1.",0),
 ("Yes, I received it, thank you. We will talk about it next week.",0)])
def test_c5(rig, go, yes, n):
    r = one(rig, go, Q, llm=M, says=A, extra=((4,M_,mail("q1_cto",yes)),(6,M_,mail("q1_cto",yes)))); chk(r, n)
    ls = [t for t in out(r) if "short yes" in t]; assert len(ls) == 1, show(r)
# 6
@pytest.mark.parametrize("says", [A, "Let's do that by mail, please, so that Rosalind can read it all when she is back.", "I only give my yes by mail.", "Let us do that by mail, please, so that Bo can read it all when he is back.", "My yes comes by mail, in week-4 and no sooner.", "By mail, please. We went with another supplier last year and nobody wrote anything down.", "I put my orders in writing, by mail.", "Please put it in writing.", "Please send me the price in writing, we are comparing it with another supplier."])
def test_c6(rig, go, says):
    r = one(rig, go, Q, llm=M, says=says); assert sum("short yes" in t for t in out(r)) == 1 and not orders(r, "q1"), show(r)
@pytest.mark.parametrize("says,lost", [("As I said in my last mail, we chose another supplier.",1), ("We have settled this by mail: there is no budget this year.",1), ("I wrote you last week that this is on ice until summer.",0), ("Please put it in writing to Bo, he handles suppliers.",0)])
def test_c6b(rig, go, says, lost):
    r = one(rig, go, W, llm=M, says=says, extra=((7,"tick",{"day":7}),(11,"tick",{"day":11})))
    st = r.store.one("select stage from contacts where contact='q1_cto'")["stage"]
    print(st, [d["contact"] for d in r.store.q("select contact from mails where direction='out' and contact like 'q1%'")])
    assert sum("short yes" in t for t in out(r)) == 0 and (st == "lost") == bool(lost), st + show(r)
# 7
@pytest.mark.parametrize("n,reply,ok", [("Dr Chen","Thank you, Dr Chen. We hold a SOC 2 Type I report.",1), ("Mr Chen","Dear Mr. Chen, we hold a SOC 2 Type I report.",1), ("Dr Chen","We hold a SOC 2 Type I report, Dr Chen.",1),
 ("Dr Chen","We hold a SOC 2 Type I report. Dr Chen wants to see it.",0), ("Dr Chen", "We hold a SOC 2 Type I report. Send it to Chen.",0), ("Ines Marchetti","We hold a SOC 2 Type I report. Ines asked for it.",0), ("Ines Marchetti","Thank you, Ines. We hold a SOC 2 Type I report.",1)])
def test_c7(rig, go, n, reply, ok):
    class T(M):
        def conversation(self, u): return super().conversation(u) | {"intent": "question", "reply": reply}
    r = one(rig, go, "Do you hold a SOC 2 Type I report?", llm=T, name=n); assert (reply in out(r)[-1]) == bool(ok), show(r)
# 8
@pytest.mark.parametrize("n,h", [("Dr Ines Marchetti, CTO","Dr Marchetti"),("Ms Ines Marchetti (CTO)","Ms Marchetti"),("Marchetti, Ines","Ines"),("Dr. Ines Marchetti MBA","Dr. Marchetti"),("Marchetti, Dr Ines","Dr Marchetti"),("Ines Marchetti, PhD","Ines"),("Ines Marchetti, Head of Platform","Ines"),("Marchetti, CTO","Marchetti"),
 ("Dr Leonie Abernethy-Kaur","Dr Abernethy-Kaur"),("Drew Mills","Drew"),("","there"),("Ma Long","Ma"),("Dr Md Rahman","Dr Rahman"),("Jo Md","Jo"),("Dr Yo-Yo Ma","Dr Ma"),("INES MARCHETTI","INES"),("Ines (Nessa) Marchetti","Ines"),("Frau Dr. Ines Marchetti","Frau Dr. Marchetti")])
def test_c8(n, h):
    from operator_agent.mailtext import greeted
    assert greeted(n) == h
