"""Can the agent has_come tell a standing sentence whose time has come from one that is still open? With the checks our code makes afterwards.

python scripts/measure_has_come.py <file with NVIDIA_API_KEY> <cases.json> <out.json>
A case: id, today, mail, answer, place (may the order be placed today?). The mistake that matters is an order that may not be placed yet.
The word rules, which read the answer first, are left out: in the program they stop some of these before the agent is asked.
"""
import asyncio, json, sys, time
from datetime import date
from pathlib import Path

import httpx, yaml

sys.path.insert(0, str(Path(__file__).parent.parent))
from operator_agent.llm import MODELS, find_json  # noqa: E402
from operator_agent.mailtext import all_come_text, come_facts, has_come_text, nothing_open, second_look_text  # noqa: E402

SPEC = {a: yaml.safe_load((Path(__file__).parent.parent / f"registry/agents/{a}.yaml").read_text(encoding="utf-8")) for a in ("has_come", "all_come", "second_look")}


async def main():
    key = next(l.split("=", 1)[1].strip().strip("\"'") for l in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if l.startswith("NVIDIA_API_KEY="))
    cases, line, out, turn = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), asyncio.Semaphore(4), [], [0.0]

    async def ask(cl, agent, text):
        s, v = SPEC[agent], {"error": "busy"}
        for n in range(8):
            now = time.monotonic()  # one call every 2 s, as the free service allows
            turn[0] = max(now, turn[0] + 2)
            await asyncio.sleep(turn[0] - now)
            try:
                r = await cl.post("https://integrate.api.nvidia.com/v1/chat/completions", headers={"Authorization": "Bearer " + key},
                                  json={"model": MODELS[0], "max_tokens": s["max_tokens_out"], "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False},
                                        "messages": [{"role": "system", "content": f"{s['instructions']}\nAnswer with one JSON object and nothing else. Its fields:\n{json.dumps(s['output'])}"}, {"role": "user", "content": "## buyer\n" + text}]})
                r.raise_for_status()
                return find_json(r.json()["choices"][0]["message"]["content"])
            except (httpx.HTTPError, ValueError, KeyError) as e:
                v = {"error": type(e).__name__}
                await asyncio.sleep(4 + 3 * n)
        return v

    async def one(cl, c):
        async with line:
            day = date.fromisoformat(c["today"])
            week = (day - date(2027, 1, 4)).days // 7 + 1
            v = await ask(cl, "has_come", has_come_text(c["mail"], c["answer"], day, week))
            ok, rest, alone = (facts := come_facts(v, c["answer"], c["mail"], day, week)) is not None, None, None
            if ok:
                rest = await ask(cl, "all_come", all_come_text(facts, c["answer"], day, week))
                ok = rest.get("missing", "?") is None and isinstance(rest.get("waits"), list) and not any(not isinstance(x, dict) or x.get("shown_by") is None for x in rest["waits"])
            if ok:
                alone = await ask(cl, "second_look", second_look_text(c["mail"], "", "") + f"\n\nToday is {day.day} {day:%B %Y}.")
                ok = nothing_open(alone)
            out.append({"id": c["id"], "place": c["place"], "says": bool(ok), "has_come": v, "all_come": rest, "mail_alone": alone})

    async with httpx.AsyncClient(timeout=45) as cl:
        await asyncio.gather(*(one(cl, c) for c in cases))
    bad, lost = [x for x in out if x["says"] and not x["place"]], [x for x in out if x["place"] and not x["says"]]
    res = {"model": MODELS[0], "cases": len(out), "errors": sum("error" in x["has_come"] or "error" in (x["all_come"] or {}) or "error" in (x["mail_alone"] or {}) for x in out), "placed_too_early": len(bad), "of_open": sum(not x["place"] for x in out),
           "held_though_clear": len(lost), "of_clear": sum(x["place"] for x in out), "answers": sorted(out, key=lambda x: str(x["id"]))}
    Path(sys.argv[3]).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v for k, v in res.items() if k != "answers"})
    by = {c["id"]: c for c in cases}
    for x in bad + lost:
        print("EARLY" if x in bad else "held", x["id"], by[x["id"]]["answer"][:160], "|", json.dumps(x["has_come"], ensure_ascii=False)[:300], "|", json.dumps(x["all_come"], ensure_ascii=False)[:160], "|", json.dumps(x["mail_alone"], ensure_ascii=False)[:160])

asyncio.run(main())
