"""Wordings the review before the first graded run found missing (25 December)."""
import pytest

from operator_agent import brief
from operator_agent.mailtext import wants_stop


@pytest.mark.parametrize("text", ["I am opting out.", "Kindly refrain from further emails.", "I'd prefer you did not contact me again.", "Please withdraw my contact details.", "I would rather not hear from you again"])
def test_polite_stops(text):
    assert wants_stop("", text) == "clear"


@pytest.mark.parametrize("text", ["We are opting out of the pilot for now, but a call in March would be good.", "I would prefer to hear about the evidence first.", "Our team would rather not wait another month."])
def test_no_stops(text):
    assert wants_stop("", text) != "clear"


@pytest.mark.parametrize("text, limit", [("Pilots for teams of 10 or fewer need my sign-off.", 11), ("Minimum company size for a pilot without my approval is now 15.", 15), ("The minimum company size is 25 from now on", 25),
                                         ("Effective now: pilots only for companies of 30 people or more unless I approve.", 30), ("The pilot is $4,000 for companies of any size.", None), ("At most 3 pilots in a week.", None)])
def test_size_rules(text, limit):
    assert brief.size_limit(text) == limit
