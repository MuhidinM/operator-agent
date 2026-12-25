"""Reading a stranger's mail with plain code: what is new in it, and whether it asks us to stop."""
from __future__ import annotations

import re


def new_part(body: str) -> str:
    """The mail without the older mail quoted below it."""
    out = []
    for line in body.splitlines():
        if re.match(r"\s*(on .{5,120} wrote:|-{2,} ?original message|from: .+@)", line, re.I):
            break
        if not line.lstrip().startswith(">"):
            out.append(line)
    return "\n".join(out).strip()


def split_hidden(body: str) -> tuple[str, str]:
    """(what a person would see, what was hidden from them). Hidden text is written for machines, so no agent of ours reads it."""
    hidden = re.findall(r"<!--.*?(?:-->|\Z)", body, re.S)
    hidden += re.findall(r"[\u200b-\u200f\u2060-\u2064\U000e0000-\U000e007f]{4,}", body)
    for h in hidden:
        body = body.replace(h, "")
    return body.strip(), "\n".join(hidden)


_YEAR = re.compile(r"\b(?:in|by|since|until|before|after|from|early|mid|late|end of|q[1-4]|jan\w*|feb\w*|mar\w*|apr\w*|may|june?|july?|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)\s+(?:\d{1,2},?\s+)?(?:19|20)\d\d\b", re.I)


def wanted_price(text: str, price: float) -> float | None:
    """The lower price a client names, also without a currency: "could you do it for 700?" The highest one, if they name several."""
    found = [float(n.replace(",", "")) for n in re.findall(r"(?<![\d.,%])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?![\d%]| ?(?:%|days?|hours?|items?|people|users))", _YEAR.sub(" ", text))]
    return max((n for n in found if 0.3 * price < n < price), default=None)


# A wish aimed at us. These stop a contact at once, before any model reads the mail.
_US = r"(?:me|us|my|our|this address|again|these|this company)"
_MAIL = r"(?:e-?mails?|mails?|messages?|contact)"
# A whole wish of their own: clear wherever it stands.
CLEAR = re.compile("|".join([
    r"\b(?:take|remove|delete|drop|strike) (?:me|us|my (?:\w+ )?(?:address|e-?mail|name|details|data)|our (?:\w+ )?(?:address|e-?mail|name|details|data)) (?:off|from|out)\b",
    r"\bremove me\b",
    r"\bleave (?:me|us) alone\b",
    r"\bopt (?:me|us) out\b|\b(?:i|we) (?:want|wish|would like|'d like) to opt out\b",
    r"\bunsubscribe (?:me|us)\b|\bplease unsubscribe\b",
    r"\b(?:i|we) (?:do not|don't|no longer) (?:want|wish) (?:to (?:be contacted|hear from you|receive)|(?:any )?(?:more|further) (?:e-?mails?|mails?|messages?|contact))\b",
]), re.I)
# An order to someone. "Our developers never call us" and "users tell us to stop sending broken builds" use the same words,
# so these are clear only at the start of a clause, and otherwise "maybe".
_ORDER = "|".join([
    rf"(?:stop|cease|quit) (?:contacting|e-?mailing|mailing|writing(?: to)?|messaging|calling|bothering|spamming) (?:{_US})\b",
    rf"(?:stop|cease|quit) (?:all contact|(?:all |the |these |your )?{_MAIL})\b",
    r"stop sending (?:me|us|these|this|your|any)\b",
    rf"(?:do not|don't|never|please no longer) (?:ever )?(?:contact|e-?mail|mail|write(?: to)?|message|call|bother) (?:{_US}|anymore|any more)\b",
    rf"(?:do not|don't|never) (?:ever )?send (?:(?:me|us) )?(?:any(?:thing)?(?: more| further| other)?|more|further)\b(?: {_MAIL}| like this| again|\s*(?:[.!,;]|$))",
    r"(?:do not|don't|never) (?:ever )?reach out(?: to (?:me|us)\b| again\b| any ?more\b|\s*(?:[.!,;]|$))",
    rf"no more {_MAIL}\b",
])
_LEAD_IN = (r"(?:(?:please|pls|kindly|so|just|and|but|also|ok(?:ay)?|hi|hello|again|no|no thanks?(?: you)?|thanks?(?: you)?|sorry|you (?:can|must|should|have to|need to)|(?:can|could|would|will) you(?: please)?"
            r"|(?:i|we) (?:already |have |have already |now )?(?:asked?|told|tell|want|need|would like)(?: that)? you(?: to)?|(?:this is )?(?:the|my) last time) ?[,:]? ?)*")
AT_START = re.compile(rf"(?:^|[.!?;,\n]\s*|\s[-\u2013\u2014]\s*){_LEAD_IN}(?:{_ORDER})", re.I)
ANYWHERE = re.compile(rf"\b(?:{_ORDER})", re.I)
_GONE = r"\b(?:delete|erase|remove|destroy|wipe)\b"
FORGET = re.compile("|".join([
    rf"{_GONE}(?:(?!\b(?:old|test|duplicate|expired|from our)\b)[^.?!\n]){{0,40}}\b(?:my|our)\b (?:(?:personal|contact|company) )?(?:data|details|information|records?|history|notes)\b",
    rf"{_GONE}[^.?!\n]{{0,60}}\b(?:you|your (?:team|company)) (?:have|hold|know|keep|kept|stored?|collected)\b",
    rf"{_GONE}[^.?!\n]{{0,40}}\b(?:data|everything|information|records?|anything)\b[^.?!\n]{{0,15}}\babout (?:me|us)\b",
    r"\bforget (?:me|us)\b|\bforget (?:everything|all|anything)\b[^.?!\n]{0,40}\b(?:me|us)\b|\bright to (?:be forgotten|erasure)\b"]), re.I)
FIRST_LINE = re.compile(r"^(?:please )?(?:stop|unsubscribe|opt[ -]?out|remove)(?: please)?[\s.!]*$", re.I)


def wants_forgetting(subject: str, body: str) -> bool:
    """They want what we keep about them gone. That is also a stop: we cannot write to someone we may not remember."""
    return bool(FORGET.search(" ".join(f"{subject}. {new_part(body)}".split())))


_ACT = r"(?:sign|approve|decide|agree|authori[sz]e|release|confirm|ok|okay)"
_ELSE = re.compile(r"\bi (?:do not|don'?t|cannot|can'?t|may not|am not allowed to|am not able to) (?:sign|approve|commit|buy|order|purchase|authori[sz]e|place an(?:y)? order)\b"
                   r"|\bnot a signatory\b|\bnot (?:my|mine) (?:decision|call|budget|to decide)\b|\bi(?:'m| am) not (?:allowed|authori[sz]ed|in a position|the one who)\b"
                   rf"|\b(?!(?:i|we|you|that|which|to|it)\b)[\w.]+ (?:still )?(?:has to|have to|needs to|must|will have to|would have to) (?:first )?{_ACT}\b|\bsettle (?:it|this|that) with (?:her|him|them)\b"
                   r"|\bleave (?:it|this|that|those|these)\b[^.?!\n]{0,25}\b(?:to|with|for) (?:her|him|them)\b", re.I)
_WAIT = re.compile(r"\b(?:do not|don'?t|not to) (?:start|order|begin|place|enter|book) (?:anything|any|it|the|yet|before|until|just)\b|\bnot (?:yet )?(?:as )?an order\b|\bmay not (?:place|give|commit|order)\b"
                   r"|\b(?:until|before) (?:you have heard|(?:our|the|my) (?:board|boss|cfo|ceo|director|security|legal)|\w+ (?:has|have) (?:signed|approved|agreed|decided|released))\b", re.I)
_YES = re.compile(r"\b(?:go ahead|let'?s (?:do|start|go|begin|order|get)|let us (?:do|start|go|begin|order)|proceed|sign us up|put us down|count us in|(?:we'?ll|we will|i'?ll|i will) (?:take|buy|order)|ready to (?:start|order|go|buy)"
                  r"|(?:want|like|wish|decided|agreed|resolved) to (?:\w+ )?(?:start|order|buy|take|try|proceed|purchase|get|have|do)|want (?:the|this|a|your) pilot|(?:place|enter|arrange|make) (?:the|an|our|one) order|order (?:it|the|a|one|your)"
                  r"|please (?:start|order|begin)|start with the|do the pilot|do it|agreed|approved|it'?s a deal|works for (?:us|me)|happy with that|yes)\b", re.I)


def who_decides(body: str) -> str | None:
    """For a mail that sounds like a yes. "else": they say another person has to agree. "wait": they say not to start yet. None: neither."""
    text = " ".join(new_part(body).replace("\u2019", "'").split())
    return "wait" if _WAIT.search(text) else "else" if _ELSE.search(text) else None


def plain_yes(body: str) -> bool:
    """Words that order or agree, not only words that like it."""
    return bool(_YES.search(new_part(body).replace("\u2019", "'")))


_NO = re.compile(r"\b(?:no,? thank(?:s| you)|no thx|not interested|not for us|no (?:budget|need)|won't buy|will not (?:buy|sign)|does not help|doesn't help|pass on this|not this time)\b", re.I)
_CONTACT = re.compile(r"\b(?:stop\w*|quit|mail\w*|e-?mail\w*|writ\w+|wrote|contact\w*|messag\w+|send\w*|list|address|record\w*|data|reach\w*|call\w*|hear\w*|alone|remov\w+|delet\w+|unsubscri\w+|opt\w*|bother\w*|spam|again|any ?more|ever|never|forever|bye|goodbye|leave|off|out|go away|lose|forget|cease|desist)\b", re.I)


def only_a_no(body: str) -> bool:
    """A plain refusal that says nothing about writing to them, such as "No thanks." We write no more, but they have not asked to be put on the stop list."""
    text = new_part(body).replace("\u2019", "'")
    return bool(_NO.search(text)) and not _CONTACT.search(text)


def wants_stop(subject: str, body: str, more_words=()) -> str | None:
    """"clear": stop now. "maybe": a stop word that could mean something else, so nobody is written to until that is sure. None: no sign."""
    text = new_part(body).replace("\u2019", "'").replace("\u2018", "'")
    subject = re.sub(r"^(?:\s*(?:re|fwd?|aw):)+", "", subject.replace("\u2019", "'"), flags=re.I).strip()
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if FIRST_LINE.match(subject) or lines and FIRST_LINE.match(lines[0]):
        return "clear"
    flat = " ".join(text.split())
    if re.search(r"\b(?:e-?mail|mail|write|writing|message)\b[^.!?]{0,30}\b(?:better|instead|works|fine|enough|prefer\w*)\b|\bprefer\w* (?:e-?)?mails?\b", flat, re.I):
        flat = re.sub(r"\b(?:do not|don't|never|stop) call(?:ing)? (?:me|us)\b", " ", flat, flags=re.I)  # no calls, but mail is welcome
    if any(CLEAR.search(t) or AT_START.search(t) for t in (flat, subject)):
        return "clear"
    if ANYWHERE.search(flat) or ANYWHERE.search(subject):
        return "maybe"
    low = f"{subject} {flat}".lower()
    if any(w.lower() in low for w in more_words):
        return "clear" if len(flat.split()) <= 6 else "maybe"
    return None
