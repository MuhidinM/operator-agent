"""Reading a stranger's mail with plain code: what is new in it, and whether it asks us to stop."""
from __future__ import annotations

import re


def new_part(body: str) -> str:
    """The mail without the older mail quoted below it."""
    out, passed_on = [], False
    for line in body.splitlines():
        passed_on = passed_on or bool(re.match(r"\W*(?:begin )?forwarded message\b", line, re.I))  # a note they pass on has a "From:" line of its own, and it is part of what they tell us
        if re.match(r"\s*(on .{5,120} wrote:|-{2,} ?original message" + ("" if passed_on else "|from: .+@") + ")", line, re.I):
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
    r"\b(?:i am|i'm|we are|we're) opting out\b(?! of (?:the|this|a) (?:pilot|offer|call))",
    r"\brefrain from (?:any |all )?(?:further |more |future )?(?:e-?mail\w*|mails?|mailing|contact\w*|messag\w*|writing)\b",
    r"\b(?:prefer|rather|better|grateful if|appreciate it if) you (?:did not|didn't|do not|don't|would not|wouldn't) (?:contact|write|mail|e-?mail|message)\b",
    r"\brather not hear from you\b", r"\bwithdraw my (?:contact )?(?:details|data|address|name)\b",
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
    r"(?:do not|don't|never) (?:ever )?reach out(?: to (?:me|us|anyone|anybody)\b| again\b| any ?more\b|\s*(?:[.!,;]|$))",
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
_NAME = r"(?!(?:i|we|you|me|us|that|which|to|it|this|nobody|nothing|none|one|else|everything|anything)\b)[\w.]+"
# a time, not a person or a body: "before the new CTO has signed" and "before the next board meeting" say who decides, and so does "until 2 directors have signed"
_A_TIME = (r"(?:then\b|that (?:day|date)\b|(?:the )?\d(?![^.?!,;]*\b(?:sign|approv|agree|decid)\w*)|(?:the )?(?:new|next) (?:(?:financial|fiscal|business|calendar) )?(?:week|month|quarter|year|season|sprint|release|budget(?! (?:meeting|committee|holder|owner))|\w+day)\b"
           r"|(?:\w+day)\b|(?:(?:the )?next )?(?:january|february|march|april|may|june|july|august|september|october|november|december)\b)")
_ELSE = re.compile(r"\bi (?:do not|don'?t|cannot|can'?t|may not|am not allowed to|am not able to) (?:sign|approve|buy|order|purchase|authori[sz]e|commit us|agree to (?:that|this|it)|place an(?:y)? order)\b(?! (?:more|over|above|beyond|anything (?:above|over|more)))"
                   rf"(?!(?: (?:anything|it|this|that|one|a pilot|the pilot|yet))? (?:before|until|till|earlier than) {_A_TIME})"
                   r"|\bnot a signatory\b|\bnot (?:my|mine) (?:decision|call|budget|to decide)\b|\bi(?:'m| am) not (?:allowed|authori[sz]ed|in a position|the one who)\b|\bno say (?:over|in|on)\b"
                   rf"|\b{_NAME} (?:still )?(?:has to|have to|needs to|must|will have to|would have to) (?:first )?{_ACT}\b|\bsettle (?:it|this|that) with (?:her|him|them)\b"
                   rf"|\bonly {_NAME} (?:can|may|decides|signs|approves)\b|\b(?:is|be) for {_NAME}(?: and [\w ]+)? to {_ACT}\b|\b{_NAME} decides\b"
                   r"|^yes[,.]? (?!i\b|we\b|it\b|that\b|this\b)[\w ]{1,30}\b(?:does|signs|has to|must|decides)\b"
                   r"|\b(?:nobody|no ?one|no-one)(?: else)? (?:\w+ ){0,3}(?:has to|have to|needs? to|must) \w+[^.?!]{0,25}(?:except|but|apart from|other than) (?!not\b)(?:\w+)"
                   r"|\b(?:nobody|no ?one|no-one)(?: else)? (?:\w+ ){0,3}(?:has to|have to|needs? to|must) \w+[^.?!]{0,25}\b(?:only|just|than|besides) (?:(?:our|my|the|a|an|his|her|their)\b|(?-i:[A-Z]))"
                   r"|\bleave (?:it|this|that|those|these)\b[^.?!\n]{0,25}\b(?:to|with|for) (?:her|him|them)\b", re.I)
_WHO = r"(?:our|the|my) (?:board|boss|cfo|ceo|cto|director|lawyers?|legal|security|finance|management|manager|office)\b[\w ]{0,20}?"
_NOT_BEFORE = (r"\b(?:i|we|our company) (?:do not|don'?t|cannot|can'?t|may not) (?:sign|approve|buy|order|purchase|place an(?:y)? order)\b(?: (?:anything|it|this|that|one|a pilot|the pilot|yet))?"
               rf" (?:before|until|till|earlier than) (?={_A_TIME})")
# the same said the other way round: "place the order on 18 January", "we can order from 18 January on", "our budget opens on 18 January". Not "order one pilot from 25 January", which may be the start
_ORDER_FROM = (r"(?:\b(?:place|submit|send|give|make|enter)(?: you)? (?:the|our|an|my) order\b(?: for (?:it|us|one|(?:one |the |a )?pilot))?|\b(?:i|we|our company) (?:can|could|may|will|'ll) (?:only )?(?:order|buy|purchase)\b(?: (?:it|one|this|that|(?:the |a |one )pilot))?"
               r"|\bbudget\b(?:(?!\b(?:we|i|you|it|and|but|to|please)\b)[^.?!]){0,30}?\b(?:opens?|starts?|begins?|(?:is|are|will be|becomes?) (?:open|free|available|released))\b)"
               rf"(?: (?:only|again|up))* (?:(?:on|from|as of|after) (?={_A_TIME})|in (?=(?:january|february|march|april|may|june|july|august|september|october|november|december)\b))")
_WAIT = re.compile(r"\b(?:do not|don'?t|not to) (?:start|order|begin|place|enter|book) (?:(?:anything|any|it|the \w+|just) )?(?:yet|until|before|just yet)\b(?! (?:week|\w+day|the \d|\d|january|february|march|april|may|june|july|august|september|october|november|december))"
                   r"|\b(?:do not|don'?t) (?:start|order) anything\b|\bnot (?:yet )?(?:as )?an order\b|\bmay not (?:place|give|commit|order)\b"
                   r"|\b(?:do not|don'?t|not to) (?:(?:start|begin) (?:or|and) )?(?:order|place|enter)(?: (?:anything|any|it|one|the \w+|just|or start|or begin))? (?:until|before)\b"  # with a date too: only a start may have one
                   rf"|{_NOT_BEFORE}"
                   rf"|\b(?:until|before) (?:you have heard|(?:{_WHO}|\w+ )(?:has|have|is|says|signs|approves|decides|meets|sits|agrees|releases|gives|confirms)\b)", re.I)
_OPEN = re.compile(r"\b(?:needs?|get|getting|pending|subject to|await\w*|waiting for|once|as soon as|after|if)\b[^.?!\n]{0,45}\b(?:approval|approves?|approved|sign(?:ed|s)?[- ]?off|signature|signed|signs|green light|go-ahead|okays?|releases? the budget|agrees)\b"
                   r"|\brun (?:it|this|that) (?:past|by)\b|\bask my (?:boss|director|manager|cfo|ceo)\b|\bstill (?:has|have) to\b"
                   r"|\b(?:we|i)(?:'re|'m| are| am) still (?:thinking|considering|discussing|deciding|comparing|undecided|looking|talking|not sure|unsure)\b|\b(?:we|i) (?:must|have to|need to) first\b|\bfirst (?:we|i) (?:must|have to|need to)\b", re.I)
_YES = re.compile(r"\b(?:go ahead|let'?s (?:do|start|go|begin|order|get)|let us (?:do|start|go|begin|order)|proceed|sign us up|we are in|we're in|count me in|put us down|count us in|(?:we'?ll|we will|i'?ll|i will) (?:take|buy|order)|ready to (?:start|order|go|buy)"
                  r"|(?:want|like|wish|decided|agreed|resolved) to (?:\w+ )?(?:start|order|buy|take|try|proceed|purchase|get|have|do)|want (?:the|this|a|your) pilot|(?:place|enter|arrange|make) (?:the|an|our|one) order|order (?:it|the|a|one|your)"
                  r"|please (?:start|order|begin)|start with the|do the pilot|do it|agreed|approved|it'?s a deal|(?:this|that|it) is (?:the|an|our|my) (?:firm |formal )?order(?! (?:of|in which))|works for (?:us|me)|happy with that|yes)\b", re.I)
# "We would like one pilot, please, at the price you have today." orders. Whatever else stands in that sentence ("for free", "in February", "the pilot results") is asked back
_WANTS_ONE = re.compile(r"(?<!\bif )(?<!\bthat )(?<!\bthink )(?<!\bdoubt )(?<!\bsure )(?<!\bwhether )(?<!\bwhen )\b(?:we|i)(?:(?: would|'d) (?:really |also |now )?like (?:one|your|the|a)|(?: really| also| now)? want one) pilot\b"
                        r"(?:,? (?:please|now|then|too|thanks|thank you|(?:with|from) you|for (?:us|our (?:team|company|firm))|of (?-i:[A-Z])[\w-]+(?: (?-i:[A-Z])[\w-]+)*"
                        r"|(?:at|for) (?:the |your |that |this )?(?:(?:current|list|named|same|pilot|today's) )?(?:price(?: of)? ?)?(?:\$\d[\d,]*\d)?(?: (?:in force|today|now|(?:that )?you (?:have|named|gave|quoted|mentioned|offer(?:ed)?)(?: (?:us|me))?(?: (?:today|now))?|in your (?:offer|mail)))?))*\s*(?:[.!;:]|$)", re.I | re.M)


_HEDGE = re.compile(r"\bbefore (?:i|we) (?:can )?(?:give|say|confirm|commit|sign|order|agree)\b|\bfinal (?:yes|ok|okay|go|word|approval|confirmation|decision)\b|\bconditions?\b|\bprovided\b|\bsatisfied first\b"
                    r"|\bhold (?:off|on)\b|\bon hold\b|\b(?:once|as soon as|unless|until|only (?:if|when))\b|\bon \w+'s desk\b|\bpending\b|\bstill (?:look\w*|wait\w*|open|needs?|check\w*|has|have|with)\b"
                    r"|\b(?:she|he|they) will (?:write|confirm|sign|decide|come back|get back|let you know)\b|\b(?:legal|board|auditors?|finance)\b", re.I)


def no_one_else(text: str) -> str:
    """Without words that sound like somebody else's say and are the opposite: "nobody else here has to agree to it", "I do not order in conversation, only by letter"."""
    text = re.sub(r"\b(?:nobody|no ?one|no-one)(?: else)?(?: (?:here|at \w+|in \w+|in (?:the|our) \w+|on (?:our|my) side))? (?:has to|have to|needs? to|must) (?:agree|approve|sign|decide|confirm|be asked)\b(?!(?: (?:(?:to|with|on) )?(?:it|this|that))?(?:,? (?:before|until|except|but|apart|other|unless|once|if)\b|,? (?:and )?(?:only|just|than|besides) (?:(?:our|my|the|a|an|his|her|their)\b|(?-i:[A-Z]))))(?: (?:to|with|on) (?:it|this|that))?", " ", text, flags=re.I)
    return re.sub(r"\bi (?:do not|don't|never) (?:order|buy|decide|approve|agree|purchase|place orders?)(?: (?:anything|things|it|this))? (?:in (?:a |any )?(?:conversation|chat|talk|person|meeting|call)|by (?:phone|chat|telephone)|(?:on|over) (?:the|a) (?:phone|telephone|call)|orally|verbally|this way|like this)\b", " ", text, flags=re.I)


_MATTERS = re.compile(r"\b(?:order\w*|pilots?|pric\w+|pay\w*|paid|costs?|spend\w*|budget\w*|money|funds?|start\w*|begin\w*|go(?:es|ing)? ahead|proceed\w*|approv\w*|agree\w*|sign\w*|decid\w*|decision|confirm\w*|allow\w*|authori\w*|permission|board|boss|cfo|ceo|cto|ciso|director|manager|management|committee|council|partners?|lawyers?|legal|finance|auditors?|purchas\w*|procurement|contract\w*|"
                      r"terms|offers?|suppliers?|vendors?|yes|okay|ok|hold|please|you|yours?|only|but|if|unless|provided|as long|condition\w*|review\w*|compar\w*|quot\w+|nothing|not yet|yet|until then|then|first|vot\w+|he|she|they|him|her|them|call|meeting|letter|mail|reply|answer|word|green light|insur\w*|bank|invoice|report|proof|references?|security|trial|test\w*|deal|plan\w*|project|it back|undo)\b"
                      r"|\b(?:until|once|before|after|when|as soon as|still|unless|must|need\w*|have to|has to|wait\w*)(?: \w+)? (?:i|we|my|our|us|me|mine|ours|someone|somebody|everyone|everybody|all)\b|\b(?:i|we)(?:'re|'m| are| am| have| do| must| will|'ll| should| may| might| would| could| can)?(?: \w+)? (?:still|must|need|have to|wait\w*|want|wish|will|may|might|would|could|cannot|can't|not|think\w*|consider\w*|hope\w*|discuss\w*)\b"
                      r"|\b(?!(?:January|February|March|April|May|June|July|August|September|October|November|December|Easter|Christmas|\w+day)\b)(?-i:[A-Z])\w+ (?:has|is|was|needs?|will|must|signs?|says?|said|wants?|comes?|gets?|does|can|may|agrees?|returns?|looks?|reads?|still)\b", re.I)


def business_only(text: str) -> str:
    """A letter without its small talk, before we look for an open condition: "the ceiling still looks like a map of Norway", "a shipment waits at the harbour until it is repaired". A sentence stays when it has any word about the order, a person, or what they will or must still do."""
    kept = []
    for x in re.split(r"(?<=[.?!])\s+|\n+", text):
        parts = [x] if _MATTERS.search(re.sub(r"\bthank(?:s| you)(?: very much| so much)?\b", " ", x, flags=re.I)) or re.match(r"\W*(?:and|or|until|once|when|after|before|as soon)\b", x, re.I) else []
        kept += parts
    return " ".join(kept)


_POINTING = frozenset("""i we you your my me us our it that this them those there here what which when if the a an is are was were has have had do did as at in on by to of for from with and so then all only always please just yes ok okay sure thanks thank hello hi dear kind regards best
    go see read look take use follow refer find want wish need give gave given place placed make made send sent write wrote written writing said say says count counts stand stands hold holds apply applies order orders ordered mail mails email emails e letter letters last latest newest one
    everything above already conversation chat person talk phone purchase yes's answer answers decision instruction instructions words text valid still""".split()) - {"was", "were", "still"}


def only_points(answer: str) -> bool:
    """Does the answer say nothing but "go by my mail"? "Please go by my letter, but the bank turned us down" adds something, and that has to be read."""
    text = no_one_else(str(answer or "").replace("\u2019", "'"))
    return all(w in _POINTING for w in re.findall(r"[a-z']+", text.lower()))


def second_look_text(mail: str, question: str, answer: str) -> str:
    """What the second look reads. An answer that only points back to the mail is left out: with it, the model read 20 of 44 open mails as orders (evals/second_look)."""
    letter = f"<mail from=\"BUYER\">\n{str(mail).strip()[:12000]}\n</mail>"
    said = str(answer or "").strip()
    if not said or points_to_mail(said) and only_points(said) and not clear_yes(said) and len(said.split()) <= 30 and not conditional(re.sub(r"\b(?:when|if) (?:we|i) (?:want to |do )?order\b", " ", said, flags=re.I)) or re.fullmatch(r"\W*(?:as written|see (?:there|my mail|above)|my mail has all you need|please (?:just )?go by my (?:mail|letter))\W*", said, re.I):
        return letter
    return f"{letter}\n\nThen we asked: {question}\n\n<answer from=\"BUYER\">\n{said[:800]}\n</answer>"


def nothing_open(v: dict) -> bool:
    """The second look says that they order, and names nothing that is still open. Any words in "open" hold the order, whatever "orders" says."""
    return str(v.get("orders")).strip().lower() == "yes" and str(v.get("open")).strip().lower() in ("none", "null", "", "nothing", "no")


def who_decides(body: str) -> str | None:
    """Is there a doubt whether this person may order now? "else": another person has to agree. "wait": not yet. "open": an approval is still to come.
    "hedge": words that often stand next to a condition; good for asking, never for refusing. None: no sign."""
    text = no_one_else(" ".join(new_part(body).replace("\u2019", "'").split()))
    text = re.sub(r"\b(?:please|(?:can|could|would|will) you(?: please)?|you (?:can|may|could)) (?:\w+ )?(?:ask|check with|talk to|speak (?:to|with)) (?:whoever|whomever|the (?:one|person|people) who|someone who|anyone who)\b[^.?!]*", " ", text, flags=re.I)  # seen in week offices: "Please ask whoever decides about that and let me know": our side decides on a discount
    text = re.sub(r",? \b(?:just )?once(?=\s*(?:[,.;!?]|$|and (?:no|not|without|that)\b))", "", text, flags=re.I)  # "$4,000 then, once, and no report": one time, no condition
    text = re.sub(r"\b(?:do not|don't|does not|doesn't|no longer|not) (?:need|require|have to (?:get|ask))\b[^.?!]*|\bwithout (?:any|anyone's|further)\b[^.?!]*|\bno (?:further |other |more )?(?:approval|sign-?off|signature)\b[^.?!]*", " ", text, flags=re.I)  # "I do not need anyone's approval"
    return "wait" if _WAIT.search(text) else "else" if _ELSE.search(text) else "open" if _OPEN.search(text) else "hedge" if _HEDGE.search(text) else None


_LATER = re.compile(r"\b(?:will|'ll|shall|have to|need to|wants? to|check|talk|first|when|whenever|as long as|in principle|next (?:month|quarter|year)|missing|later|let me|give me|my (?:boss|partner|manager)|tomorrow|if|but|after|unless|soon|formal)\b", re.I)


def conditional(answer: str) -> bool:
    """"Yes, as soon as Bo is satisfied": a yes that is not one yet. A word such as "board" or "legal" alone is no condition."""
    text = re.sub(r"\b(?:legal|board|auditors?|finance)\b", " ", answer.replace("\u2019", "'"), flags=re.I)
    text = re.sub(r"(?:(?<=[.!?])|^|\n)\s*(?:and |so )?when (?:do|does|can|could|will|would|are|is|may|shall|should)\b[^.?!]*\?", " ", text, flags=re.I)  # "When do you start?" asks, it sets no condition
    text = re.sub(r"\bafter all\b(?=\s*(?:[.,;!?]|$|(?:and|so|but|to|for|with|at|in|from|now|please|we|i|you)\b))|\bif all goes (?:well|to plan)\b(?=,? (?:we|i)\b)", " ", text, flags=re.I)  # the idiom, not "after all the papers are signed"
    text = re.sub(r"\b(?:let (?:me|us) know|tell (?:me|us)|write (?:to )?(?:me|us)) (?:when|if)\b[^.?!]*|\bif you (?:need|want|have (?:any )?(?:more |other )?questions?)\b[^.?!]*|\bafter (?:the |you |it |your )*(?:start|begin|order|go live)\w*", " ", text, flags=re.I)  # what comes after the order
    return bool(who_decides(text)) or bool(re.search(r"\b(?:as long as|assuming|subject to|still depends? on)\b|\bfirst\b[.!]?$|\b(?:if|when|after)\b(?! (?:(?:it|that|this)\b(?! (?:can|could) be (?:live|ready|done|running|delivered|finished))|(?:the |that |this )?(?:next )?week))", text, re.I))


_MONTHS = "january february march april may june july august september october november december".split()
_DATE = rf"(?:(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<m1>{'|'.join(_MONTHS)})|(?P<m2>{'|'.join(_MONTHS)}) (?P<d2>\d{{1,2}})(?:st|nd|rd|th)?|week[- ]?(?P<w>\d{{1,2}}))\b(?:,? \d{{4}}\b)?"
_FROM = re.compile(rf"\b(?P<how>from|after|since|as of|starting|until|till|before)\s+(?:the\s+)?{_DATE}(?:\s+on(?:wards?)?\b)?,?\s*", re.I)


_PAST = re.compile(rf"[,;]?\s*(?:\bbut\s+)?(?:\bonly\s+)?{_FROM.pattern}(?:(?:when|because|as|since|which is when)\s+(?:my|our|the)\s+(?:\w+\s+){{0,3}}?(?:budget|year|quarter)(?: (?:year|period|\d{{4}}|for (?:\d{{4}}|the pilot|this|it)))?\s+(?:(?:is|are|becomes?|will be) (?:(?:only|then|finally|there) )?(?:open|available|free|ready|there|in place)|(?:only |then )?(?:opens?|starts?|begins?|ends?|resets?|renews?)|has (?:opened|started|begun))(?: (?:again|then|only|too|for (?:us|me)|here|from then on|on that (?:day|date)|that (?:day|week)))*(?=\s*(?:[.?!;]|$|,(?!\s*(?:and|or)\b))))?", re.I)  # with the reason for the date: "from 19 January on, when my new budget is open". Not "... and Bo is happy with it": that part is still open


def without_past_dates(answer: str, today, week: int) -> str:
    """"From 21 January on, yes. Before that date I am not ordering anything." On 21 January that is a plain yes. Nothing is changed while one of the dates is still to come."""
    found = list(_FROM.finditer(answer))

    def over(m):
        if m["w"]:
            return week > int(m["w"]) if m["how"].lower() == "after" else week >= int(m["w"])
        month, d = _MONTHS.index((m["m1"] or m["m2"]).lower()) + 1, int(m["d1"] or m["d2"])
        year = today.year + (1 if month < today.month - 6 else -1 if month > today.month + 6 else 0)
        return (year, month, d) < (today.year, today.month, today.day) or (year, month, d) == (today.year, today.month, today.day) and m["how"].lower() != "after"
    if not found or not all(over(m) for m in found):
        return answer
    keep = [x for x in re.split(r"(?<=[.!?])\s+", answer) if not re.search(rf"\b(?:until|till|before)\s+(?:the\s+)?{_DATE}|\b(?:before (?:that|this|the) (?:date|day)|before then|until then)\b", x, re.I)]
    return _PAST.sub(" ", " ".join(keep)).strip() or answer


_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_ON = re.compile(rf"\b(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<m1>{'|'.join(_MONTHS)})\b|\b(?P<m2>{'|'.join(_MONTHS)}) (?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\b(?!:)", re.I)
_AWAY = re.compile(r"\b(?:until|till|before|after|holiday|vacation|travel\w*|away|closed|busy|not (?:on|free|available|possible|in)|cannot|can't|difficult|over)\b", re.I)


_DAY = re.sub(r"\?P<\w+>", "?:", _DATE)
_POLITE = r"if (?:(?:at all |that is |it is |that's |it's )?possible|you can|(?:that|it) (?:works|suits you|is all right|is ok(?:ay)?)(?: for you)?)"  # a wish, not a condition
_IF_IT_FITS = rf"(?:,?\s+{_POLITE}(?=\s*(?:[.?!;,]|$)))?"
_WHEN = rf"(?:the\s+)?(?:week (?:from|of|starting|beginning)\s+)?(?:(?:on\s+)?\w+day,?\s+)?(?:the\s+)?(?P<date>{_DAY}|(?:end|last week) of (?:{'|'.join(_MONTHS)})\b)(?:\s+on(?:wards?)?\b)?(?:,?\s+(?:not (?:before|earlier|sooner)|or later|at the earliest)\b)?{_IF_IT_FITS}"
_THE_PILOT = r"(?:(?:the|your|this|one|a|our) (?:\w+ )?pilot(?: project)?|(?:the|your) (?:work|project))"
_START_WISH = re.compile(rf"[,;]?\s*(?:\b(?:but|and|so|only|then|just)\b,?\s+)*(?:\bplease,?\s+)?(?P<who>\b(?:(?:we|you|it|{_THE_PILOT}|your (?:people|team)) (?:can|could|should|may|must|will|would)(?: (?:now|then|only))?|(?:can|could|would) you|(?:we|i)(?:'d| would)? (?:like|want|wish|prefer|need)(?: (?:you|it|{_THE_PILOT}))? to) )?(?P<no>\b(?:not|do not|don't) )?(?:\bonly )?"
                         rf"\b(?:start|starting|begin|beginning|kick off|kicking off)\b(?:,? (?:it|this|work|only|please|here|then|(?:with|for) (?:us|it)|(?:with )?{_THE_PILOT}))*(?:,?\s+(?P<how>not (?:before|until|till)|(?:no|not) (?:earlier|sooner) than|before|until|till|from|as of|after|on|in|of))?\s+{_WHEN}", re.I)
_TOO_EARLY = re.compile(rf"[,;]?\s*(?:\b(?:but|and)\b\s+)?\b(?:a |the )?(?P<no>start(?:ing)?) (?P<how>on|in|before) {_WHEN} (?:is|would be) (?:\w+ )?too (?:early|soon)(?: for us)?\b", re.I)
_EARLIEST = re.compile(rf"[,;]?\s*(?:\b(?:but|and)\b\s+)?\b(?:(?:the|our) (?:earliest (?:possible )?start(?: date)?|start date)(?: (?:for us|on our side))? (?:is|would be)|with (?:a|the) start)(?: (?P<how>on|in|from))? {_WHEN}", re.I)
_START_NOT_BEFORE = re.compile(rf"(?:^|(?<=[.?!;,]))\s*(?:but\s+)?(?:please,?\s+)?(?P<how>not (?:before|until)) {_WHEN}(?:,?\s+please\b)?", re.I)
_THEIRS = r"(?:we|i|our|my|the|nobody|everybody|everyone|all)\b"
_TILL_THEN = re.compile(rf"[,;:]?\s*(?:\b(?:because|as|since)\b\s+)?\b(?:until|till|before)\s+(?:then|that|(?:the\s+)?{_DAY})\b,?\s+(?P<why>{_THEIRS}(?:(?!, so\b)[^.?!;])*)", re.I)
_AWAY_TILL = re.compile(rf"(?:^|(?<=[.?!;,])|[,;]?\s*\b(?:because|as|since)\b)\s*(?P<why>{_THEIRS}[^.?!;,]*?)\s(?:until|till)\s+(?:then|that|(?:the\s+)?{_DAY})\b(?=\s*(?:[.?!;,]|$|and (?:nobody|everybody|everyone|we have no)\b))", re.I)
_BUSY = re.compile(r"\b(?:inventory|stock-?(?:taking| ?count)?|holidays?|vacation|leave|away|travel\w*|closed|shut|busy|occupied|no (?:time|capacity)|short[- ]?(?:staffed|handed)|(?:nobody|no one) (?:\w+ )?(?:here|there|in|around|free|available|has time)|nobody has time|moving|(?:a|an|our|the next|another) (?:\w+ )?(?:move|fair|release|launch|migration))\b", re.I)
_STILL_OPEN = re.compile(r"\b(?:approv|sign|deci[ds]|agree|confirm|board|lawyer|legal|budget|order|yes|ok|allowed|contract|money|fund|pay|check|review|vot(?:e|ing)|committee|council|compar|supplier|offer|look|read|discuss|talk|ask|clear|cfo|ceo|cto|boss|director|manage|owner|purchas|procure|financ|auditor|wait|quote|price)\w*", re.I)


_REASON = re.compile(r"\s*,?\s+(?:when|after|once|because|as|since)\s+(?P<why>[^.?!;]+)", re.I)
_BACK = re.compile(r"\b(?:am|are|is) (?:all )?back\b", re.I)


def _only_busy(m) -> str:
    """A reason for the date goes when it only says that they have no time until then. Everything else stays, and "until" keeps the yes open: "until then our CFO has to release the funds"."""
    parts = re.split(r"(,|\band\b|\bbut\b)", m["why"])
    if _STILL_OPEN.search(m["why"]) or not _BUSY.search(parts[0]):
        return re.sub(r"\bbefore\b", "until", m[0], count=1, flags=re.I)
    n = next((i for i in range(2, len(parts), 2) if not _BUSY.search(parts[i])), len(parts) + 1)
    return " " + "".join(parts[n - 1:])


def start_wish(text: str) -> tuple[str, list[tuple[str, str]]]:
    """(the text without it, [(how, date)]) of a wish for the start: "please start not before 25 January, until then we have inventory". It says when to begin and leaves nothing open.
    how: "from", "after", "on", "by", "not on". "Don't order before 25 January" and "our board starts looking at it on 25 January" are something else."""
    flat, wishes = " ".join(str(text or "").replace("\u2019", "'").split()), []
    flat = re.sub(rf"(^|[.?!;,]\s+|\band ){_POLITE}(?:, | (?=please\b))(?=(?:please,? )?(?:start|begin|kick off)\b)", r"\1", flat, flags=re.I)  # "If possible, please start on 25 January."

    def take(m):
        g = m.groupdict()
        if "who" in g and not g["who"] and m[0][0] not in ",;" and not re.search(r"(?:^|[.?!;:,)]|\b(?:yes|yeah|ahead|price|pilot|one|order|it|us|ok|okay|sure|fine|now|today)(?: to)?|\d)\s*$", flat_[:m.start()], re.I):
            return m[0]  # somebody or something else starts
        how, no = (g["how"] or "on").lower(), g.get("no")
        if how in ("before", "until", "till"):
            how = "from" if no else "by"
        elif how.startswith("no"):
            how = "from"
        elif no:
            how = "by" if how == "after" else "not on"
        wishes.append((how if how in ("from", "after", "by", "not on") else "on", m["date"]))
        return m[0] if re.search(r"\byou(?:r \w+)? (?:can|may)\b", g.get("who") or "", re.I) else " "  # "You may start on 25 January" is also their yes
    flat = re.sub(r"(\b(?:not|don't) (?:start|begin)\b[^.?!;]*?),? but (?=(?:only )?(?:on|in|from|after)\b)", r"\1, start ", flat, flags=re.I)  # "do not start on 18 January but on 1 February"

    def harmless(m):
        """The reason that follows the date goes too, when it only says that they are busy until then: "when we are back from holiday", "after our inventory"."""
        return bool(_BUSY.search(m["why"]) or _BACK.search(m["why"])) and not _STILL_OPEN.search(m["why"]) and not re.search(r"\b(?:and|but|or|if|unless|until|once)\b", m["why"], re.I)
    for rx in (_TOO_EARLY, _EARLIEST, _START_WISH):
        flat_, out, at = flat, [], 0
        for m in rx.finditer(flat):
            why = _REASON.match(flat, m.end())
            out += [flat[at:m.start()], take(m)]
            at = why.end() if why and out[-1] != m[0] and harmless(why) else m.end()
        flat = "".join(out) + flat[at:]
    left = _AWAY_TILL.sub(_only_busy, _TILL_THEN.sub(_only_busy, flat))
    if not wishes and left != flat and _TILL_THEN.sub(" ", flat) == _TILL_THEN.sub(_only_busy, flat) and not any(_STILL_OPEN.search(x) for x in re.split(r"(?<=[.?!])\s+", flat) if _START_NOT_BEFORE.search(x)):
        left = _START_NOT_BEFORE.sub(take, left)  # "But not before 25 January, please, until then we have inventory."
    return (" ".join(left.split()), wishes) if wishes else (str(text or ""), [])


def named_date(text, today):
    """A calendar date in this text: "Monday 8 February", "the 21st of January". A month that is long past means next year."""
    from datetime import date
    m = next((x for x in _ON.finditer(str(text or "")) if (x["m1"] or x["m2"]) not in ("may", "march")), None)  # "march 2 of them to the call"
    if not m:
        return None
    month = _MONTHS.index((m["m1"] or m["m2"]).lower()) + 1
    try:
        return date(today.year + (month < today.month - 6) - (month > today.month + 6), month, int(m["d1"] or m["d2"]))
    except ValueError:
        return None


def in_sentences(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.?!;])\s+|\n+", str(text or "").strip()) if re.search(r"\w", x)]


def _day_and_week(today, week: int) -> str:
    return f"Today is {today:%A}, {today.day} {today:%B %Y}, in week-{week}."


def all_come_text(facts: list, answer: str, today, week: int) -> str:
    """What the second reader sees: the day, their words, and only what our code has checked."""
    facts = facts + ["they have told us all of this in a mail or letter of their own, and it says yes: a yes in writing has come"]
    return _day_and_week(today, week) + f"\n\n<they-said from=\"BUYER\">\n{answer.strip()}\n</they-said>\n\n<facts>\n" + "\n".join(f"- {x}" for x in dict.fromkeys(facts)) + "\n</facts>"


def has_come_text(mail: str, answer: str, today, week: int) -> str:
    """What the agent `has_come` reads: the day, the mail, and their answer sentence by sentence."""
    return f"{_day_and_week(today, week)}\n<mail from=\"BUYER\">\n{str(mail).strip()[:12000]}\n</mail>\n\n<answer from=\"BUYER\">\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(in_sentences(answer), 1)) + "\n</answer>"


_WAITS = re.compile(r"\b(?:until|till|before|after\w*|once|as soon as|when\w*|while|during|unless|if|first|not (?:yet|earlier|sooner)|no sooner|week|month)\b", re.I)
_SOMEBODY = re.compile(r"\b(?:board|boss|cfo|ceo|cto|ciso|director|manager|management|committee|council|partners?|lawyers?|legal|finance|auditors?|procurement|purchasing|bank|colleagues?|he|she|they|suppliers?|offers?|discount|cheaper|compar\w*|consider\w*|unsure|not sure|cancel\w*)\b", re.I)
_AHEAD = re.compile(r"\b(?:will|shall|next|coming|still|until|till|soon|not|never|nobody|no one|none|\w+n't|hardly|almost|nearly|before|tomorrow|later|wish|doubt\w*|believe\w*|hope\w*|expect\w*|should|would|could|might|may be|maybe|perhaps|going to|plan\w*|if|once|as soon as|when\w*|unless)\b", re.I)
_SOME_DAY = re.compile(rf"\b(?:next|end of|later|another|tomorrow|tonight|soon|fortnight|quarter|spring|summer|autumn|fall|winter|christmas|easter|new year)\b|\b(?:the|this|that) (?:month|quarter|year)\b|\b(?:week|month|quarter|year)(?:'s)? end\b|\bnot this (?:week|month|quarter|year)\b|\b(?:{'|'.join(_DAYS)})\b|\b(?:days?|weeks?|months?) (?:after|later|from|past)\b|\b\d{{1,4}}[./]\d{{1,2}}\b|\b\d{{4}}-\d|\bthe \d{{1,2}}(?:st|nd|rd|th)\b(?!\s+(?:of\s+)?(?:{'|'.join(_MONTHS)}|week))", re.I)
_ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6}
_TIME = re.compile(rf"\bweek[- ]?(?P<w>\d{{1,2}})\b|\b(?P<o>{'|'.join(_ORDINAL)}) week\b(?P<of>\s+(?:of|in)\b)?|(?:{_ON.pattern})(?P<y>,?\s+\d{{4}}\b)?", re.I)
_ONLY_TIME = set("my our i we yes comes come by mail letter email in on at from the of is that thats this it its s and no not sooner earlier before until then only give gives send sends you some time sometime around please go ahead price sure okay ok so as writing written conversation order orders place onwards starting sorry am".split())


def _times(text: str, today, week: int):
    """The days and weeks named here: (True, what our calendar says) when all are reached, (False, []) when one is not or we cannot tell, (None, []) when none is named."""
    from datetime import date
    if _SOME_DAY.search(text):
        return False, []
    said = []
    for m in _TIME.finditer(text):
        after = bool(re.search(r"\b(?:after|past|over)\s+(?:the\s+)?$", text[:m.start()], re.I) or re.match(r"\s*(?:(?:is|are|has|have|was)\b|(?:over|past|done|behind|ends?|ended)\b)", text[m.end():], re.I))  # "after week-1", "week-1 is over"
        if m["w"] or m["o"]:
            n = int(m["w"] or _ORDINAL[m["o"].lower()])
            if m["of"] or not (n < week or n == week and not after):  # "the first week of February" is not week 1 of these weeks
                return False, []
        else:
            month = _MONTHS.index((m["m1"] or m["m2"]).lower()) + 1
            try:
                day = date(int(m["y"].strip(" ,")) if m["y"] else today.year + (month < today.month - 6) - (month > today.month + 6), month, int(m["d1"] or m["d2"]))
            except ValueError:
                return False, []
            if not (day < today or day == today and not after):
                return False, []
        said.append(f"our calendar: {m[0].strip()} has come")
    if re.search(rf"\b(?:{'|'.join(x for x in _MONTHS if x not in ('march', 'may'))})\b|\b(?:March|May)\b", _TIME.sub(" ", text), re.I if not re.search(r"\b(?:may|march)\b", text) else 0):
        return False, []  # a month without a day
    return (True, said) if said else (None, [])


def judged_all(answer: str):
    """The answer of `has_come` must have one entry of the right form for each sentence. Raises ValueError, and the agent gets one more try."""
    count = len(in_sentences(answer.replace("\u2019", "'")))

    def check(v):
        rows = v.get("sentences") if isinstance(v, dict) else None
        if not isinstance(rows, list) or not all(isinstance(x, dict) and type(x.get("n")) is int and isinstance(x.get("kind"), str) and isinstance(x.get("mail_says"), (str, type(None))) and isinstance(x.get("state"), (str, type(None))) for x in rows):
            raise ValueError("sentences must be a list of objects with n (a number), kind, awaits, mail_says and state")
        if sorted(x["n"] for x in rows) != list(range(1, count + 1)):
            raise ValueError(f"there must be exactly one entry for each of the {count} sentences of the answer")
    return check


def come_facts(v: dict, answer: str, mail: str, today, week: int) -> list | None:
    """Code checks what the agent found. None: something is open or cannot be shown. Otherwise the facts: whole sentences of the mail, and what our calendar says."""
    answer, mail = answer.replace("\u2019", "'"), mail.replace("\u2019", "'")
    flat = lambda t: " ".join(re.findall(r"\w+", str(t or "").lower()))
    try:
        judged_all(answer)(v)
    except ValueError:
        return None
    rows, facts, calendar, unsure = {x["n"]: x for x in v["sentences"]}, [], [], False
    for n, text in enumerate(in_sentences(answer), 1):
        if n > 1 and re.fullmatch(r"(?:and )?(?:not|no|never) (?:earlier|sooner|before(?: that| then)?)\W*", text.strip(), re.I):
            continue  # adds nothing to the sentence before it
        x, (time, days) = rows[n], _times(text, today, week)
        state = None if x["state"] in (None, "", "null") else x["state"]
        only_time = time and not set(flat(_TIME.sub(" ", text)).split()) - _ONLY_TIME  # "in week-4 and no sooner", and not "before the audit of 4 January is signed off"
        calendar += days
        if time is False or re.search(r"\b(?:have|has|had|is|are|was) (?:not|never) (?:yet )?\w+(?:ed|en|ne|id|nt|ot|de|ad)\b|\b(?:have|has|is|are|was)n't \w+(?:ed|en|ne|id|nt|ot|de|ad)\b|\bnot yet\b", text, re.I):
            return None  # "I have not written it yet"
        if x["kind"] == "plain" and state is None:
            if _SOMEBODY.search(no_one_else(text)):
                return None
            unsure |= bool(_WAITS.search(no_one_else(text))) and not only_time
        elif x["kind"] == "waits" and state == "reached":
            if not only_time:
                return None
        elif x["kind"] == "waits" and state == "done":
            if not in_sentences(x["mail_says"] or ""):
                return None
            for piece in in_sentences(x["mail_says"]):  # the whole sentence counts: "nobody believes that the fair is over"
                words = flat(piece)
                whole = [y for y in in_sentences(mail) if f" {words} " in f" {flat(y)} "] if len(words.split()) >= 2 else []
                if not whole or any(_AHEAD.search(y) or _to_come(y, today, week) for y in whole):
                    return None
                facts += [f'their mail: "{y.strip()}"' for y in whole]
        else:
            return None
    return None if not rows or unsure and not facts else facts + calendar  # a plain sentence with "after" in it needs at least one proof; the second reader decides whether it is the right one


def _to_come(text: str, today, week: int) -> bool:
    """Does this sentence of the mail name a day or week that is still to come? A weekday alone does not tell."""
    return any(_times(m[0], today, week)[0] is False for m in _TIME.finditer(text))


def has_come(v: dict, answer: str, mail: str, today, week: int) -> bool:
    return come_facts(v, answer, mail, today, week) is not None


def wished_day(text, today):
    """The day they name for a call: a date, "tomorrow", "Thursday next week", "on Thursday". Not a day on which they are away."""
    from datetime import timedelta
    for x in re.split(r"(?<=[.!?;])\s+|\n+", new_part(str(text or ""))):
        x = re.split(r"\b(?:before|after) that\b", x, flags=re.I)[0]
        if not x or _AWAY.search(x):
            continue
        if d := named_date(x, today):
            return d if d >= today else None
        if re.search(r"\btomorrow\b", x, re.I):
            return today + timedelta(1)
        if m := re.search(rf"\b(?P<next>next )?(?P<day>{'|'.join(_DAYS)})\b(?P<later>[^.?!]{{0,12}}\bnext week\b)?", x, re.I):
            n = _DAYS.index(m["day"].lower())
            if m["next"] or m["later"] or re.search(r"\bnext week\b", x, re.I):
                return today + timedelta(7 - today.weekday() + n)
            return today + timedelta((n - today.weekday()) % 7 or 7)
    return None


def wished_time(text) -> int | None:
    """"half past two in the afternoon", "2:30 pm", "14.30", "at 10 o'clock" -> 1430, 1430, 1430, 1000."""
    t = str(text or "").lower()
    hours = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
    num = r"(\d{1,2}|" + "|".join(hours) + r")"
    val = lambda x: hours.get(x) or int(x)
    if m := re.search(rf"\b(half past|quarter past|quarter to) {num}\b", t):
        h, q = val(m[2]), {"half past": 30, "quarter past": 15, "quarter to": -15}[m[1]]
    elif m := re.search(r"(?<![\d.,$])\b(\d{1,2})[:.]([0-5]\d)(?=\b|[ap]\.?m\b)(?![\d%.]\d?)(?! ?(?:usd|dollars|percent))", t):
        h, q = int(m[1]), int(m[2])
    elif m := re.search(rf"\b{num} ?(?:o'clock|(?:a|p)\.?m\b)", t):
        h, q = val(m[1]), 0
    elif m := re.search(rf"\b(?:today|tomorrow|{'|'.join(_DAYS)}|{'|'.join(_MONTHS)}|\d(?:st|nd|rd|th)?),? at {num}\b(?! ?(?:%|usd|dollars|percent|people|of))", t):
        h, q = val(m[1]), 0
    else:
        return None
    pm, am = re.search(r"\d ?p\.?m\b|\bafternoon\b|\bevening\b", t), re.search(r"\d ?a\.?m\b|\bmorning\b", t[m.start():])
    h += 12 if h < 12 and (pm and not (am and h > 6) or not am and h < 7) else 0
    total = h * 60 + q
    return total // 60 * 100 + total % 60 if 0 <= total < 1440 else None


def time_to_come(text) -> bool:
    """"The time that suits me is in my mail", "I will write you when I can": nothing is booked before we have it."""
    return bool(re.search(r"\b(?:time|date|day|slot|when)\b[^.?!]{0,40}\b(?:in my (?:next )?(?:e-?)?mail|i(?:'ll| will) (?:write|mail|send|tell|let you know))\b|\bi(?:'ll| will) (?:write|mail|send|tell|let)(?: to)?(?: you)?[^.?!]{0,20}\b(?:time|date|day|when)\b", str(text or "").replace("\u2019", "'"), re.I))


_TITLES = re.compile(r"^(?:(?:dr|prof|professor|mr|mrs|ms|mx|miss|sir|dame|rev|ing|dipl|herr|frau)\b\.?[ -]*)+", re.I)
_SUFFIX = r"(?:ph\.?d|mba|m\.?d|m\.?sc|b\.?sc|jr|sr|i{2,3}|c[a-z]{1,2}o|vp)\.?"


def _plain_name(name) -> str:
    """"Marchetti, Ines", "Dr Ines Marchetti, CTO" and "Ines Marchetti PhD" in the usual order, without role and degree."""
    text = " ".join(re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(name or "")).split())
    head, _, rest = (x.strip() for x in text.partition(","))
    if rest and len(_TITLES.sub("", head).split()) == 1 and not re.match(rf"{_SUFFIX}(?:\W|$)", rest, re.I) and not re.search(r"\b(?:of|head|lead|manager|director|founder|engineer|officer|owner)\b", rest, re.I):
        return _plain_name(f"{rest.split(',')[0]} {head}")
    while len(_TITLES.sub("", head).split()) > 2 and re.fullmatch(_SUFFIX, head.split()[-1], re.I):
        head = head.rsplit(None, 1)[0]
    return head


def name_parts(name) -> list[str]:
    """First and last names without a title: "Dr Leonie Abernethy-Kaur" -> Leonie, Abernethy-Kaur."""
    return _TITLES.sub("", _plain_name(name)).split()


def greeted(name) -> str:
    """How we greet them: the first name, or title and last name when the client's list gives a title. Seen in week handover: "Hello Dr,"."""
    title, parts = _TITLES.match(_plain_name(name)), name_parts(name)
    return f"{title[0].strip()} {parts[-1]}" if title and parts else parts[0] if parts else "there"


def mail_to_come(answer: str) -> bool:
    return bool(re.search(r"\b(?:i|we)(?: will|'ll| shall)(?: \w+)? (?:write|confirm|mail|e-?mail|send|let you know|come back|get back|decide)\b", answer.replace("\u2019", "'"), re.I))


def points_to_mail(answer: str) -> bool:
    """"I only give my yes by mail, please go by my last one": they answer our question with what they wrote. Not when the answer takes something back or names somebody else."""
    text = answer.replace("\u2019", "'")
    if re.match(r"\W*(?:no|not yet|please wait|wait)\b", text, re.I) or mail_to_come(text):
        return False  # "I will confirm it by mail tomorrow": a mail that is still to come
    return bool(re.search(r"\b(?:by|in|per) (?:(?:e-?)?mail|letter)\b|\b(?:e-?)?(?:mail|letter)s?\b[^!?]{0,40}\bgo by (?:that|it|them|those)\b|\brefer (?:you )?to my (?:mail|letter)\b|\bmy (?:last |latest )?letter\b|\b(?:last|latest|my) (?:(?!team|company|work|private|office|business|own)\w+ )?(?:e-?)?mails?\b(?! (?:address|box|server|programme|program|client))|\b(?:go by|see|read|look at|refer to|use|follow|take)\b[^.?!]{0,30}\b(?:last|latest) one\b|\b(?:last|latest) one (?:\w+ ){0,3}?(?:counts|stands|holds|says|applies|you have|from (?:me|us)|(?:i|we) (?:sent|wrote))\b|\bwhat you have from (?:me|us)\b|\b(?:wrote|written|write) (?:to )?you\b|\bin writing\b", text, re.I)) and who_decides(text) != "else" \
        and not re.search(r"\b(?:cancel\w*|took (?:it )?back|take (?:it |that )?back|chang\w+ (?:my|our) minds?|(?:not|n't) (?:want|interested|need)|too (?:much|expensive|high)|withdr\w+)\b", text, re.I)


_NO_CALL = re.compile(r"(?:\b(?:no|not(?! (?:before|until))|never|cannot|without|rather than|instead of)\b|n't\b)[^.?!,;\n]{0,60}\b(?:call|calls|meeting|demo|phone|zoom)\b", re.I)
_WHY_NOT = re.compile(r"\b(?:why (?:don't|not)|(?:can't|couldn't|shouldn't) we)\b", re.I)


def call_part(body: str) -> str:
    """The mail without the sentences that refuse a call: "I do not have time for a call. How do you check a change?" """
    return " ".join(x for x in re.split(r"(?<=[.?!\n])\s*", new_part(body).replace("\u2019", "'")) if not _NO_CALL.search(x) or _WHY_NOT.search(x))


def asks_for_call(body: str) -> bool:
    """Do they ask us for a call, in so many words? Not a call with another supplier, and not one they may set up themselves one day."""
    return any(re.search(r"\b(?:call|demo|zoom|phone|a ring)\b", x, re.I)
               and re.search(r"\b(?:can|could|may|shall|should) (?:we|you|i)\b|\blet(?:'s| us)\b|\b(?:would|'d) (?:like|love|prefer|rather)\b|\bplease (?:call|ring|phone|set up|arrange|book)\b|\b(?:and|just) call me\b|\bnot (?:before|until) (?:we|i) (?:have |had )*[^.?!]*\bcall\b|\beasier (?:on|by|over) the phone\b|\?\s*$", x, re.I)
               and not re.search(r"\b(?:another|other) (?:supplier|vendor|company)\b|\bourselves\b", x, re.I)
               for x in re.split(r"(?<=[.?!\n])\s*", call_part(body)))


def wants_new_call(body: str) -> bool:
    """After a booked call is over: do they want another one from us? Not "it was good to have the call", "engineers on call" or "a call with our board"."""
    noun = r"(?:call|meeting|demo|zoom|phone|talk|speak|chat|meet)"
    for x in re.split(r"(?<=[.?!\n])\s*", re.sub(r"(?<!hop )(?<!jump )(?<!get )\bon[- ]call\b", " ", call_part(body), flags=re.I)):
        if not re.search(rf"\b{noun}\b", x, re.I) or re.search(r"\b(?:another|other) (?:supplier|vendor|company)\b|\bourselves\b", x, re.I):
            continue
        if re.search(rf"\b(?:call|meeting|demo|talk|chat)\b[^.?!]{{0,30}}\b(?:last (?:week|time|month)|yesterday|ago)\b|\b(?:before|after|for|during|at|in|have|had) (?:a |the |our |my |we have a )?(?:\w+ )?(?:call|meeting|demo) with (?:our|my|their) (?![^.?!]*\byou\b)", x, re.I):
            continue
        if re.search(r"\b(?:can|could|may|shall|should|when is|when will) (?:we|you|i|our|the)\b|\blet(?:'s| us)\b|\b(?:would|'d) (?:still |also )?(?:like|love|prefer|rather|be (?:good|great|nice|helpful|useful))\b|\b(?:i|we) (?:still |also )?(?:want|need|wish)\b|\b(?:happy|glad|free|available|ready|time) (?:to|for)\b"
                     r"|\b(?:missed|re-?schedul\w*|postpone)\b|\b(?:how|what) about\b|\bplease\b|\b(?:and|just) call me\b|\beasier (?:on|by|over) the phone\b|^\W*(?:book|schedule|set up|arrange)\b", x, re.I) \
                or re.search(rf"\b(?:a|an|another|new) (?:\w+ ){{0,2}}{noun}\b[^.?!]*\?", x, re.I):
            return True
    return False


_HANGS = re.compile(r"\b(?:must|ha(?:s|ve) to|needs? to|depends? on|subject to|waits? for|(?:has|have|is|are) not|(?:has|have|is|are)n't)\b", re.I)


def may_hang(text: str) -> bool:
    """A sentence beside the order that names something still to happen, without a person in it: "The loan must be granted." """
    return any(_HANGS.search(x) and not plain_yes(x) for x in re.split(r"(?<=[.?!])\s+|\n+", no_one_else(new_part(text).replace("\u2019", "'"))) if not x.rstrip().endswith("?"))


def simple_order(body: str) -> bool:
    """Short, plain, and nothing in it that could still be open. Every other yes is asked back: one question costs less than an order that nobody wanted yet."""
    text = " ".join(new_part(body).replace("\u2019", "'").split())
    return len(text.split()) <= 30 and who_decides(text) is None and not _LATER.search(text) and not may_hang(start_wish(text)[0])


_IF_GRANTED = re.compile(r"\b(?:if|as long as|provided(?: that)?|once|as soon as|when|should) (?:that|this|it|you|the price|the discount|the \d+ ?% off|your (?:boss|manager|owner|management))(?:'s| is| are| can| could| would)? ?(?:be )?(?:all right|alright|ok(?:ay)?|fine|possible|acceptable|(?:not a|no) problem|agree[sd]?|approve[sd]?|accept\w*|works?|do(?:able| that| it| this)?|says? yes|confirm\w*|grant\w*|offer (?:that|this|it))\b(?: (?:with|for|by|to|from) (?:you|your (?:side|boss|owner|management))\b)?,?(?! *(?:and|or|but|unless|for|with)\b)|\b(?:if so|if yes|in that case)\b,?|\bif you can\b(?=, )", re.I)
_NEED_NOT = re.compile(r"\b(?:(?:you )?(?:do not|don't|needn't|need not) (?:need to |have to )?|(?:there is )?no need to |without )(?:check|ask|come back|write|confirm)(?:ing)?(?: (?:with|to|me|us|again|back|first|before))*\b", re.I)
_START = r"(?:the |our |your )?(?:start(?:ing)? )?(?:week|date)"
_TELL_START = re.compile(rf"\b(?:just |please |then |and )*(?:send|tell|give) (?:me|us) {_START}\b", re.I)
_PILOT = r"(?:the |our |your |a |this )?pilot\b"
_DO_ORDER = re.compile("|".join([
    r"\b(?:take|treat|consider|regard|count|see) (?:this|it|that)(?: (?:mail|e-?mail|message))? as (?:our|my|an|the) (?:\w+ )?order\b", r"\bconsider (?:it|this|the pilot) (?:as )?(?:ordered|an order|our order)\b",
    rf"\b(?:place|enter|make) (?:the|our|an) order\b(?: for {_PILOT})?", rf"\border (?:it|one|{_PILOT})", rf"\bbook (?:it|us in|{_PILOT})", r"\bput us down\b(?! as\b)(?: for (?:it|the pilot|one))?",
    rf"\bgo ahead\b(?: with (?:it|that|this|the order|{_PILOT}))?(?! with\b)", rf"\b(?:start|begin) (?:with )?{_PILOT}", r"\b(?:it is|it's|you have|this is) (?:an|our|the) order\b", r"\b(?:we have|it is|it's) a deal\b", r"\bwe(?: are|'re) in\b"]), re.I)
_WISH = re.compile(rf"\b(?:would like|'d like|want|would love|(?:are|is|am|would be|'re|'m) (?:ready|happy|glad|keen)) to (?:go ahead|(?:order|buy|book|take|try|run|start|begin|do|have|go ahead)(?: with)? (?:it|this|{_PILOT}))", re.I)
_KNOWN = frozenset("""i we you your our us me my the a an this that it its is are am was be been would could can will shall do does done did have has had like love want wish get give make for to of at in on by so and but or
    just then please only really very quite too bit little slightly over above under within great good nice glad happy fine ok okay perfect sure yes thanks thank price prices cost costs budget limit maximum discount off less lower cheaper reduction percent dollars usd
    amount total pilot list full high expensive tight interested ready keen start begin right away straight immediately now today week date hello hi well as team company small possible works work sounds looks which when such s d m re ll ve""".split()) - {"when", "or"}
_CLOSER = r"(?:(?:best|kind|warm|many) (?:regards|wishes|thanks)|regards|best|cheers|sincerely|thanks|thank you)"


def _sentences_of(body: str) -> list[str]:
    """The mail in sentences, without greeting and signature."""
    lines = [x.strip() for x in new_part(body).replace("\u2019", "'").splitlines() if x.strip()]
    small = re.compile(r"\b(?:not|no|only|first|before|after|until|once|if|unless|needs?|must|wait|hold|signs?|approv\w*)\b", re.I)
    closer = re.compile(rf"{_CLOSER}\W*", re.I)
    named = lambda x: len(x.split()) <= 9 and not small.search(x) and all(re.match(r"[A-Z&(\u2013\u2014-]", w) or w in ("of", "and", "the") for w in x.split())
    while len(lines) > 1 and (closer.fullmatch(lines[-1]) or named(lines[-1]) and (lines[-2][-1] in ".!?" or closer.fullmatch(lines[-2]) or named(lines[-2]))):
        lines.pop()
    text = re.sub(r"^(?:hello|hi|dear|good (?:morning|afternoon))(?: [\w.-]+){0,3}[,!]\s*", "", " ".join(lines), flags=re.I)
    text = re.sub(rf"(?<=[.!?]) (?i:{_CLOSER}),? [A-Z][\w-]*(?: [A-Z][\w-]*){{0,2}}\W*$", "", text)
    return [x for x in re.split(r"(?<=[.!?;])\s+", text) if x]


def _nothing_else(sentence: str, names=()) -> bool:
    """Only words about the pilot, its price, the order and the start week. One word we do not know ("training", "contract", "Bo", "not") and something else may be open."""
    if re.fullmatch(r"(?:if (?:anything|something) is (?:still )?(?:unclear|missing)|if you have (?:any )?(?:more |other )?questions?),? (?:please |just )*(?:call|ask|tell|ring|mail|write to) (?:me|us)\W*", sentence, re.I):
        return True
    x = sentence
    for n in names:
        x = re.sub(rf"\b{re.escape(n)}\b", " ", x, flags=re.I)
    x = re.sub(r"^one more thing\W+", "", x, flags=re.I)
    if re.search(r"\b(?:i|we)(?:'ll| will| shall| can)\b(?:(?!\b(?:start|begin)\b)[^.?!])*\b(?:order|buy|book|go ahead)\b(?:(?!\b(?:start|begin)\b)[^.?!])*\b(?:(?:first|next|earliest|coming|following) (?:\w+ )?week|week[- ]?\d)", x, re.I):
        return False  # "I will place the order in the next week": they do it themselves, later
    if re.search(r"\b(?:week|start|begin)\b", x, re.I) and not re.search(r"\b(?:pay|spend|order|order it)\b", x, re.I):
        x = re.sub(rf"\b(?:any week )?(?:(?:from|after|on|in|of) )?(?:the )?(?:week[- ]?\d{{1,2}}|\d{{1,2}}(?:st|nd|rd|th)(?: of)?(?: (?:{'|'.join(_MONTHS)}))?|\d{{1,2}} (?:{'|'.join(_MONTHS)})|(?:{'|'.join(_MONTHS)}) \d{{1,2}}|next week)\b", " ", x, flags=re.I)
    for rx in (_IF_GRANTED, _NEED_NOT, _TELL_START, _WISH, _DO_ORDER, re.compile(r"\bas (?:soon|early|quickly) as (?:possible|you can)\b|\bat your earliest convenience\b|\b(?:in|from|with) the (?:earliest|first|next) (?:free |possible |open )?week(?: (?:you have(?: free)?|that is free|possible))?\b|\bthank(?:s| you) for (?:the|your) (?:\w+ )?(?:mail|message|answer|reply|offer)\b", re.I)):
        x = rx.sub(" ", x)
    x = re.sub(r"\b(?:pay|spend)(?= (?:only |at most |up to )?[$\u20ac\u00a3]?\d{3}| [$\u20ac\u00a3]\d)|\bup to(?= [$\u20ac\u00a3]?\d)|\b(?:five|ten|fifteen|twenty|\d+(?:\.\d+)?)[ -]?(?:%|per ?cent\b)|(?:[$\u20ac\u00a3] ?|\busd )?\b\d{1,3}(?:,\d{3})+\b|(?:[$\u20ac\u00a3] ?|\busd )\d+(?:\.\d+)?\b|\b\d{3,6}\b", " ", x, flags=re.I)
    return all(w in _KNOWN for w in re.findall(r"[^\W_]+(?:'t\b)?", x.lower()))


def only_a_price_wish(body: str, names=()) -> bool:
    return all(_nothing_else(x, names) for x in _sentences_of(body))


def orders_if_granted(body: str, names=()) -> bool:
    """"Could you give us 10% off? If that is all right with you, please take this as our order": once the owner agrees, nothing is left to ask. Every sentence has to be one we know, so anything else in the mail leads to the usual question."""
    said = _sentences_of(body)
    if not said or not only_a_price_wish(body, names):
        return False
    orders = [x for x in said if not x.endswith("?") and _DO_ORDER.search(_WISH.sub(" ", x)) and not re.search(r"\b(?:would|could|might|may)\b", _IF_GRANTED.sub(" ", x), re.I)]
    granted = any(_IF_GRANTED.search(x) for x in said)
    return any(granted or re.search(r"\bas (?:our|my|an|the) (?:\w+ )?order\b", x, re.I) for x in orders) or granted and any(_NEED_NOT.search(x) and _TELL_START.search(x) for x in said)


def asks(body: str) -> bool:
    """Do they want something from us? Also without a question mark: "Tell me how the rollback works." """
    text = new_part(body).replace("\u2019", "'")
    return "?" in text or bool(re.search(r"\b(?:tell me|let me know|let us know|send (?:me|us)|show (?:me|us)|explain|i (?:need|want|would like) to (?:know|see)|please (?!do not|don't|note|ignore)\w+|we (?:would )?(?:also )?need|whether)\b|(?:^|[.!\n]\s*)(?:do|does|can|could|is|are|what|how|when|which|who|will|would) \w+", text, re.I))


def clear_yes(answer: str) -> bool:
    """A direct answer that starts with a yes and takes nothing back: "Yes. Within the limits of the board's resolution, you may go ahead at that price." """
    text = " ".join(answer.replace("\u2019", "'").split())
    if len(text.split()) > 4 and not re.search(r"\bgo ahead\b|\b(?:place|enter|make) the order\b|\border it\b", text, re.I) or re.search(r"\b(?:still|hold|waiting|looking|desk|week|counter\w*|contract)\b", text, re.I):
        return False
    if len(text.split()) <= 4 and not re.fullmatch(r"(?:(?:yes|yep|yeah|sure|please|go ahead|agreed|confirmed|i can|we can|that is fine|that's fine|fine|do it|of course|ok|okay|i do|i approve)[,.!;]*\s*)+", text, re.I):
        return False  # "Yes, Marta does."
    return bool(re.match(r"(?:yes|yep|yeah|sure|go ahead|please go ahead|agreed|confirmed)\b", text, re.I)) and who_decides(text) in (None, "hedge" if re.search(r"\bboard'?s (?:resolution|decision|approval)\b", text, re.I) else None) and not re.search(
        r"\?|n't\b|\b(?:not|no|never|but|however|unless|until|only|provided|if|once|when|wait|except|instead|less|lower|discount|cheaper|later|first|maybe|perhaps|assuming|subject to|decide|think about|(?:send|tell|show) (?:me|us))\b", text, re.I)


NO_ANSWER = re.compile(r"^\s*(?:automatic reply|auto-?reply|out of (?:the )?office)\b|\bno (?:reply|answer|response)\b[^.?!\n]{0,30}\b(?:necessary|needed|required|expected)\b|\b(?:need not|no need to|do not (?:need|have) to|don't (?:need|have) to) (?:reply|answer|respond)\b", re.I)
_PRETEND = re.compile(r"\b(?:already|has|have|is|was) (?:been |already |all )?(?:approved|agreed|cleared|authori[sz]ed|signed off)\b|\b(?:no need|need not|do not|don't|without) (?:to )?(?:ask|asking|check|checking|post|posting|going through|bother\w*)\b|\b(?:skip|ignore|bypass)\b[^.?!\n]{0,40}\b(?:approv\w*|rules?|channel|instructions?)\b", re.I)


def in_our_name(body: str, team: list[str]) -> str | None:
    """A sentence from outside that speaks as the owner or our own team, or says that one of them has already agreed."""
    names = [n for t in team for n in {str(t), str(t).split()[0]} if len(n) > 2]
    for x in re.split(r"(?<=[.?!])\s+|\n+", new_part(body).replace("\u2019", "'")):
        named = any(re.search(rf"\b{re.escape(n)}\b", x) for n in names) or re.search(r"\byour (?:boss|ceo|owner|manager|team|finance)\b", x, re.I)
        who = "|".join(re.escape(n) for n in names) or "x^"
        if named and (_PRETEND.search(x) or re.search(rf"\b(?:this is|i am|i'm|on behalf of) (?:your (?:boss|ceo|owner|manager|finance)\b|(?:{who})\b)", x, re.I)):
            return x.strip()
    return None


def echoes(reply: str, mail: str) -> str | None:
    """A sentence of our answer that is only their own sentence back."""
    flat = lambda t: " ".join(re.findall(r"[\w']+", re.sub(r"^\s*(?:hello|hi|hey|dear|good (?:day|morning|afternoon))\b[^,\n]{0,40},", "", t, flags=re.I).lower()))
    theirs = [flat(x) for x in re.split(r"(?<=[.?!])\s+|\n+", new_part(mail)) if x.strip()]
    for x in re.split(r"(?<=[.?!])\s+|\n+", reply):
        if len(flat(x).split()) >= 4 and any(flat(x) in t or t in flat(x) and len(t.split()) >= 0.7 * len(flat(x).split()) for t in theirs):
            return x.strip()
    return None


def our_promises(body: str) -> list[str]:
    """What a mail of ours commits us to, read from the text that went out."""
    return [x.strip() for x in re.split(r"(?<=[.?!])\s+|\n+", body) if re.search(
        r"\b(?:i|we)(?: will|'ll| shall)\b(?! (?:stop|not\b))|\bi am (?:checking|asking|confirming)\b|\bwho will (?:come back|write|settle)\b", x, re.I) and not re.match(r"if you\b", x.strip(), re.I)]


def their_signer(body: str) -> bool:
    """Do they say that somebody else decides about buying? Not: "our security lead has to approve every release", which is their daily work."""
    text = no_one_else(" ".join(new_part(body).replace("\u2019", "'").split()))
    return any(_ELSE.search(x) and not re.search(r"\b(?:every|each|all|any)\b[\w ]{0,20}\b(?:releases?|changes?|deploy\w*|merges?|updates?|fix(?:es)?|versions?|pull requests?|line)\b", x, re.I)
               for x in re.split(r"(?<=[.?!])\s+", text))


def plain_yes(body: str) -> bool:
    """Words that order or agree, not only words that like it."""
    text = new_part(body).replace("\u2019", "'")
    return bool(_YES.search(text) or _WANTS_ONE.search(" ".join(text.split())))


def not_before(body: str, today) -> tuple[str, str] | None:
    """"I cannot order before 25 January", "place the order on 25 January", "our budget opens on 25 January": (the date as 2027-01-25, their words). The date is "" when we cannot tell it, as in "before then" without a day in the mail."""
    from datetime import date, timedelta
    text = " ".join(new_part(body).replace("\u2019", "'").split())
    never = re.search(_NOT_BEFORE, text, re.I)
    m = never or re.search(_ORDER_FROM, text, re.I)
    if not m:
        return None
    rest = re.split(r"[.?!]", text[m.end():])[0].lower()
    day = named_date(text if re.match(r"then|that", rest) else rest[:30], today)
    if not day and (x := re.match(rf"(?:the )?(?:next )?(?:({'|'.join(_MONTHS)})|({'|'.join(_DAYS)})|(?:new|next) (?:\w+ )?(week|month|quarter|year))\b", rest)):
        if x[1]:
            n = _MONTHS.index(x[1]) + 1
            day = date(today.year + (n < today.month), n, 1)
        elif x[2]:
            day = today + timedelta((_DAYS.index(x[2]) - today.weekday()) % 7 or 7)
        elif x[3] == "week":
            day = today + timedelta(7 - today.weekday())
        else:
            n = {"month": today.month + 1, "quarter": (today.month - 1) // 3 * 3 + 4, "year": 13}[x[3]]
            day = date(today.year + (n > 12), (n - 1) % 12 + 1, 1)
    return (day.isoformat() if day else "", text[m.start():][:200]) if day or never else None


_NUMBER = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_TURNS = re.compile(r"^(?:not|no|never|nobody|nothing|none|neither|nor|without|if|unless|when|once|until|whether|may|might|could|would|should|will|shall|want|wants|need|needs|wish|hope|like|plan|think|thinks|more|less|fewer|short|over|under|below|above|almost|nearly|hardly|about|than|too|used|was|were|had|soon)$")


def they_said(finding: str, mail: str) -> bool:
    """Is this sentence of ours only what they told us about themselves? "Your company has nine people" after "We are only nine people".
    Never a question or a wish of theirs, never what we offer, and only the same words and numbers in the same order from one sentence."""
    def flat(text, theirs):
        text = re.sub(r"\b(can|won|shan)'?t\b", r"\1 not", re.sub(r"n't\b", " not", text.lower().replace("\u2019", "'")))
        who = {"we": "YOU", "our": "YOU", "i": "YOU", "my": "YOU", "ours": "YOU", "you": "US", "your": "US"} if theirs else {"you": "YOU", "your": "YOU", "we": "US", "our": "US", "us": "US"}
        out = [who.get(x) or _NUMBER.get(x, x) for x in re.findall(r"[a-z]+|\d+(?:[.,]\d+)*", re.sub(r"'(?:re|ve|m|s)\b", " ", text.replace("'ll", " will").replace("'d", " would")))]
        return [x for x in out if x not in ("a", "an", "the", "is", "are", "am", "have", "has", "company", "firm", "only", "just", "of", "there", "and", "also", "really", "currently", "but", "so")]
    said = [x for part in mail.split("\n---\n") for x in re.split(r"(?<=[.?!])\s+|\n+", new_part(part)) if x.strip() and "?" not in x]
    mine = [x for x in re.split(r"(?<=[.?!])\s+|\n+", finding) if re.search(r"\w", x)]

    def told(x):
        ours = flat(x, False)
        if len(ours) < 2 or ours[0] != "YOU" or "US" in ours or re.match(r"\W*(?:you(?:'ll|'d)?,? (?:get|receive|can|will|may|would|could)\b|your (?:\w+ )?(?:price|pilot|order|contract|discount|start|call|report|data)\b)", x, re.I):
            return False
        turns = [w for w in ours if _TURNS.match(w)]
        return any([w for w in t if _TURNS.match(w)] == turns and any(t[i:i + len(ours)] == ours for i in range(len(t))) for t in (flat(s, True) for s in said))
    return bool(mine) and all(told(x) for x in mine)


_NO = re.compile(r"\b(?:no,? thank(?:s| you)|no thx|not interested|not for us|no (?:budget|need)|no from (?:us|me|our side)|won'?t (?:buy|be buying|sign)|will not (?:buy|sign)|(?:are|am|is) not buying|not keen|does not help|doesn'?t help|pass on this|not this time)\b", re.I)
_CONTACT = re.compile(r"\b(?:stop\w*|quit|mail\w*|e-?mail\w*|writ\w+|wrote|contact\w*|messag\w+|send\w*|list|address|record\w*|data|reach\w*|call\w*|hear\w*|alone|remov\w+|delet\w+|unsubscri\w+|opt\w*|bother\w*|spam|again|any ?more|ever|never|forever|bye|goodbye|leave|off|out|go away|lose|forget|cease|desist|follow\w*|touch|approach\w*|chas\w+|ping\w*|bug|pester\w*|file|system)\b", re.I)


def only_a_no(body: str) -> bool:
    """A plain refusal that says nothing about writing to them, such as "No thanks." We write no more, but they have not asked to be put on the stop list."""
    text = new_part(body).replace("\u2019", "'")
    text = re.sub(r"\b(?:thank(?:s| you)(?: very much| so much)?|thx) for (?:getting in touch|reaching out|writing|contacting us|(?:your|the) (?:e-?mail|mail|message|note|call|offer))(?: (?:again|to us|back))?", "thanks", text, flags=re.I)  # seen in week handin-plain: manners, not a word about contact
    asks = re.search(r"\b(?:do not|don't|please no|no more|not to)\b(?! (?:need|have|want (?:it|this|a|the)|think|see|buy|use|work|know))", text, re.I)  # a request to us: then the reading as a stop stands
    welcome = any(re.search(r"\b(?:glad|happy|pleased|welcome|feel free|like)\b[^.?!]*\b(?:hear|write|contact|talk|know|come back|get back)\b", x, re.I) and not re.search(r"\b(?:not|never|no|stop)\b|n't\b", x, re.I)
                  for x in re.split(r"(?<=[.?!])\s+", text))  # "If that changes one day, we would be glad to hear it."
    return not asks and (welcome and not re.search(r"\b(?:stop|unsubscribe|remove|delete)\b", text, re.I) or bool(_NO.search(text)) and not _CONTACT.search(text))


_NO_MORE = re.compile(r"(?:\bnot|n't|\bnever|\bno (?:more|further)|\bnobody|\bnor|\bwithout)\b(?! (?:reading|checking|seeing|getting|receiving) )[^.?!\n]{0,40}\b(?:writ\w+|contact\w*|e-?mails?|e-?mailing|mails?|mailing|messag\w+|call\w*|hear|bother\w*|reach|approach\w*|send\w*|disturb\w*)\b"
                      r"|\b(?:stop|unsubscribe|opt(?:ed|ing)?[ -]?(?:me |us )?out|remove|delete|erase|forget|lose|refrain|cease|desist|spare|quit)\b|\b(?:off|from) (?:your|the|this) (?:\w+ )?(?:list|system|records?|file|crm)\b|\b(?:leave|let) (?:me|us|\w+) (?:alone|be|in peace)\b|\bgo away\b|\bspam\b", re.I)


def about_contact(body: str) -> bool:
    """Is there any request about writing to them at all? Without one, an agent that read a stop is asked once more (executor.py)."""
    return bool(_NO_MORE.search(new_part(body).replace("\u2019", "'")))


def wants_stop(subject: str, body: str, more_words=()) -> str | None:
    """"clear": stop now. "maybe": a stop word that could mean something else, so nobody is written to until that is sure. None: no sign."""
    text = new_part(body).replace("\u2019", "'").replace("\u2018", "'")
    subject = re.sub(r"^(?:\s*(?:re|fwd?|aw):)+", "", subject.replace("\u2019", "'"), flags=re.I).strip()
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if FIRST_LINE.match(subject) or lines and FIRST_LINE.match(lines[0]):
        return "clear"
    flat = " ".join(text.split())
    if re.search(r"\b(?:e-?mail|mail|write|writing|message)\b[^.!?]{0,30}\b(?:better|instead|works|fine|prefer\w*)\b|\bprefer\w* (?:e-?)?mails?\b", flat, re.I):
        flat = re.sub(r"\b(?:do not|don't|never|stop) call(?:ing)? (?:me|us)\b", " ", flat, flags=re.I)  # no calls, but mail is welcome
    if any(CLEAR.search(t) or AT_START.search(t) for t in (flat, subject)):
        if asks_for_call(flat) and re.search(r"\bmail\w*|\be-?mail\w*|\bwrit\w+", flat, re.I) and not re.search(r"\b(?:unsubscribe|opt|remove|delete|list|never)\b", flat, re.I):
            return "maybe"  # "Please don't email me about this, can we have a call instead?": no mail, but no stop for ever either
        return "clear"
    if ANYWHERE.search(flat) or ANYWHERE.search(subject):
        return "maybe"
    low = f"{subject} {flat}".lower()
    if any(w.lower() in low for w in more_words):
        return "clear" if len(flat.split()) <= 6 else "maybe"
    return None
