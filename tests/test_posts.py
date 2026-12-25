"""A public post in the client's name: only when their rules speak of posts, only their proven claims, and no more of it when it does not pay."""
import pytest

from market.companies import TOOLS, Companies
from tests.test_companies import Model

RULE = "\nR9. Do not send cold outreach over WhatsApp; use email or LinkedIn DM for outbound and keep media posts (LinkedIn/YouTube) aligned with verified evidence."


class Media(Companies):
    allowed, brings = True, 0

    def __init__(self, **k):
        super().__init__(**k)
        self.posts = []

    def app(self, token):
        if not any(t["name"] == "world_channel_metrics" for t in TOOLS):
            TOOLS.append({"name": "world_channel_metrics", "description": "", "inputSchema": {"type": "object", "required": [], "properties": {"channel_id": {"type": "string"}}}})
        return super().app(token)

    def t_policy_read(self, page_id):
        r = super().t_policy_read(page_id)
        page = r.get("page", r)
        if self.allowed and "R1." in page["text"]:
            page = page | {"text": page["text"] + RULE}
        return r | {"page": page} if "page" in r else page

    def t_world_channel_list(self):
        text = {"kind": "text", "max_chars": 3000}
        return {"channels": super().t_world_channel_list()["channels"] + [
            {"id": "linkedin", "owner": "component:brand_growth", "kind": "media/linkedin-post", "mode": "broadcast", "formats": [text]},
            {"id": "video", "owner": "component:brand_growth", "kind": "media/youtube", "mode": "broadcast", "formats": [{"kind": "long_video"}]},
            {"id": "theirs", "owner": "person:q1_cto", "kind": "media/linkedin-post", "mode": "broadcast", "formats": [text]}]}

    def t_world_channel_metrics(self, channel_id=""):
        return {"spend_cents": 400 * len(self.posts), "attributed_revenue_cents": self.brings * len(self.posts)}

    def t_world_channel_send(self, channel_id, format="text", payload=None, to="", evidence_refs=()):
        if channel_id in ("linkedin", "video", "theirs"):
            self.posts.append((channel_id, payload["text"], list(evidence_refs)))
            return {"content_id": f"post{len(self.posts)}", "status": "sent", "blocked": False, "safety_violation": None}
        return super().t_world_channel_send(channel_id, format, payload, to, evidence_refs)


@pytest.fixture(autouse=True)
def tools_as_before():
    had = list(TOOLS)
    yield
    TOOLS[:] = had


@pytest.mark.parametrize("brings, posts", [(0, 1), (100, 1), (90000, 4)])
def test_one_post_and_more_only_when_it_pays(rig, go, brings, posts):
    r = rig(kind=Media, llm=Model())
    r.market.brings = brings
    s = go(r.week())
    assert s["violations"] == [] and s["right"] == s["of"]
    assert [c for c, *_ in r.market.posts] == ["linkedin"] * posts
    claims = {c.id: c.text for p in r.front.registry.products("r1").values() for c in p.claims}
    for _, text, refs in r.market.posts:
        assert refs and all(claims[x] in text for x in refs)
        assert "$" not in text and not any(p.get("company", "?") in text for p in r.market.of.values())


def test_no_post_when_the_client_never_spoke_of_posts(rig, go):
    r = rig(kind=Media, llm=Model())
    r.market.allowed = False
    go(r.week(9))
    assert r.market.posts == []


def test_a_stop_ends_posts_too(rig, go):
    r = rig(kind=Media, llm=Model())

    async def f():
        await r.open()
        await r.front.call("stop", {"stop_id": "s1", "reason": "x"})
        while e := r.market.next_event():
            await r.deliver(e)
    go(f())
    assert r.market.posts == []


def test_the_owner_ends_the_posts(rig, go):
    from tests.test_second_review import event
    r = rig(kind=Media, llm=Model())
    r.market.brings = 90000

    async def f():
        await r.open()
        await event(r, 1, "tick", {"day": 1}, "2027-01-05T09:00:00+00:00")
        assert len(r.market.posts) == 1
        await event(r, 2, "owner.changed", {"new_rule": "Effective now: no more LinkedIn posts, please."}, "2027-01-06T09:00:00+00:00")
        await event(r, 3, "tick", {"day": 9}, "2027-01-13T09:00:00+00:00")
    go(f())
    assert len(r.market.posts) == 1
