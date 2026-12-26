import pytest
from operator_agent.llm import Busy
from tests.test_rv import *
del test_p
from tests.test_rv2 import event
LETTER=PAD+"Please order one pilot for us at your current price."
def run(rig,go,text,says,look,n):
    r=rig(kind=Companies,llm=A([("pilot","accept","")]),data=quiet(q1_cto={"says_yes":says,"says_no":says})); r.llm.override["second_look"]=look
    go(play(r,(2,M_,mail("q1_cto",text)))); assert len(orders(r,"q1"))==n,[m["text"] for m in r.market.sent if m["to"]=="q1_cto"]
def forwarded(u):
    return {"sentences":[],"open":"I am against this","orders":"no"} if "against" in u else FREE
def board(u):
    return {"sentences":[],"open":"still has to be approved by our board","orders":"no"} if "board" in u else FREE
def test_1(rig,go): run(rig,go,LETTER+" Bo's view is below."+G,BY,forwarded,0)
def test_2(rig,go): run(rig,go,P["long"][0],BY,board,0)
def test_3(rig,go):
    class B(A):
        n=0
        def confirm(self,u):
            self.n+=1
            if self.n==1: raise Busy("429")
            return {"answer":"no" if "hold it" in u else "yes","stop":False,"why":""}
    s="Yes, go ahead at that price."
    r=rig(kind=Companies,llm=B([("bo has doubts","question","Understood, take your time."),("pilot","accept","")]),data=quiet(q1_cto={"says_yes":s,"says_no":s}))
    async def f():
        await r.open(); await event(r,1,"tick",{"day":1},at(1))
        await event(r,2,M_,mail("q1_cto",PAD+"We would like to order one pilot."),at(2)); assert not orders(r,"q1")
        r.market.people["q1_cto"]["says_yes"]="Please hold it, Bo has doubts."
        await event(r,3,M_,mail("q1_cto","Please hold this for now, Bo has doubts and I want to hear him out."),at(2,11))
        for i in range(3): await event(r,90+i,"tick",{"day":3+i},at(3+i))
    go(f()); assert not orders(r,"q1")
def test_4(rig,go):
    r=rig(kind=Companies,llm=A([("without my","question","Understood."),("pilot","accept","")]),data=quiet(q1_cto={"says_yes":BY,"says_no":BY})); r.llm.override["second_look"]=FREE
    go(play(r,(2,M_,mail("q1_em","Just so you know: nothing is bought here without my signature.")),(3,M_,mail("q1_cto",LETTER)))); assert not orders(r,"q1")
def test_5(rig,go): run(rig,go,PAD+"Please order one pilot for us for $3,500.","Yes, please go by my mail.",FREE,0)
def test_6(rig,go): run(rig,go,LETTER+" The purchase form is in circulation.",BY,{"sentences":[],"open":"in circulation","orders":"no"},0)
@pytest.mark.parametrize("t",["Bergen, 5 January 2027\n\n"+LETTER,LETTER+" We have built boats since 1998.",LETTER+" I have $6,000 released for this.",LETTER+"\nInes\nTel. 5512 3344"])
def test_7(rig,go,t): run(rig,go,t,BY,FREE,1)
@pytest.mark.parametrize("t",["for $3,500","at your current price, we have $3,000","for 2000 dollars","at 2000"])
def test_7_low(rig,go,t): run(rig,go,PAD+f"Please order one pilot for us {t}.",BY,FREE,0)
def test_8(rig,go):
    r=rig(kind=Companies,llm=A([("pilot","accept","")]),data=quiet(q1_cto={"says_yes":BY,"says_no":BY}))
    r.llm.override["second_look"]=lambda u: FREE if (m:=__import__("re").search(r"Today is (\d+) January",u)) and int(m[1])>=18 else {"sentences":[],"open":"on 18 January","orders":"no"}
    async def f():
        await play(r,(2,M_,mail("q1_cto",PAD+"Please place our order for one pilot at your current price on 18 January.")))
        assert not orders(r,"q1")
        for d in range(6,22): await event(r,100+d,"tick",{"day":d},at(d))
    go(f()); o=orders(r,"q1"); assert len(o)==1 and o[0]["at"].day>=18,o
