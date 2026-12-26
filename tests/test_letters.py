"""Unseen week "letters" (26 December): long friendly letters. Small talk is no condition, and a real condition between the small talk still is one."""
import pytest

from market.companies import Companies
from operator_agent.executor import not_mine
from operator_agent.mailtext import business_only, conditional, points_to_mail, their_signer, who_decides
from tests.conftest import go, rig  # noqa
from tests.test_harbour import A
from tests.test_judgement import M_, mail, orders, play, quiet

ORDER = "We would like to go ahead. Please take this letter as our order for one pilot of Verified Change Delivery at your current price, and start in the earliest week you have free."
TALK = ["The pipe above the workshop has been mended, thank you, although the ceiling still looks like a map of Norway.", "There are two large church instruments coming in after Easter.", "Each time a shipment waits at the harbour until it is repaired.",
        "If it snows, the road is closed.", "The dog sleeps when it rains.", "Nobody else here has to agree to it.", "The exhibition is open until June."]
OPEN = ["Our lawyer still has to look at it.", "Bo is away until Monday, and nothing moves without Bo.", "We are still thinking about it.", "But not until the roof is paid.", "This holds once the auditors have been here.", "Only if my brother is happy with it, of course.",
        "Until I am back, do nothing.", "Nobody else has to agree, except our bank.", "Nobody has to sign before the board has met.", "Cornelia has to see it first.", "We must first sell the old boat.", "Until then it is only a plan.", "I hope to have the money after Easter."]


@pytest.mark.parametrize("talk", TALK)
def test_small_talk_does_not_hold_an_order(talk):
    x = business_only(f"{ORDER} {talk}")
    assert ORDER.split(". ")[1][:40] in x and not who_decides(x) and not conditional(x), x


@pytest.mark.parametrize("talk", OPEN)
def test_a_condition_between_the_small_talk_stays(talk):
    x = business_only(f"The weather is dreadful. {ORDER} {talk} The dog sleeps when it rains.")
    assert who_decides(x) or conditional(x), x


@pytest.mark.parametrize("text, other", [("I do not order in conversation, only by letter. What I have written to you there is what counts.", False), ("Nobody else here has to agree to it.", False), ("I do not order anything here, Bo does.", True), ("I don't decide this.", True), ("Bo has to agree to it.", True)])
def test_who_orders(text, other):
    assert bool(who_decides(text) == "else" or their_signer(text) or not_mine(text)) == other
    assert points_to_mail(text) == ("letter" in text)


@pytest.mark.parametrize("extra, n", [(TALK[0], 1), (TALK[1] + " " + TALK[2] + " " + TALK[5], 1), (OPEN[0], 0), (OPEN[2], 0), (OPEN[9], 0)])
def test_the_letter_is_the_order(rig, go, extra, n):
    says = "I do not order in conversation, only by letter. What I have written to you there is what counts."
    r = rig(kind=Companies, llm=A([("pilot", "accept", "")]), data=quiet(q1_cto={"says_yes": says, "says_no": says}))
    go(play(r, (2, M_, mail("q1_cto", f"Dear all,\nI hope the new year has begun well for you.\n{ORDER}\n{extra}\nWith kind regards,\nInes"))))
    assert len(orders(r, "q1")) == n, [m["text"] for m in r.market.sent if m["to"] == "q1_cto"]
