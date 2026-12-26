"""Can a model tell a real order from one that is still open? Measured before it may decide anything.

python scripts/measure_second_look.py <file with NVIDIA_API_KEY> <cases.json> <out.json> [model]
The mistake that matters is "hold" read as an order: that would buy something nobody ordered. The other one only costs a question.
"""
import asyncio, json, random, sys, time
from pathlib import Path

import httpx, yaml

sys.path.insert(0, str(Path(__file__).parent.parent))
from operator_agent.llm import MODELS, find_json  # noqa: E402
from operator_agent.mailtext import nothing_open, second_look_text  # noqa: E402

SPEC = yaml.safe_load((Path(__file__).parent.parent / "registry/agents/second_look.yaml").read_text(encoding="utf-8"))
SYSTEM = f"{SPEC['instructions']}\nAnswer with one JSON object and nothing else. Its fields:\n{json.dumps(SPEC['output'])}"


async def main():
    key = next(l.split("=", 1)[1].strip().strip("\"'") for l in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if l.startswith("NVIDIA_API_KEY="))
    cases, model = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), sys.argv[4] if len(sys.argv) > 4 else MODELS[0]
    random.Random(7).shuffle(cases)
    line, out = asyncio.Semaphore(3), []

    async def one(cl, i, c):
        await asyncio.sleep(i * 4)
        async with line:
            text = second_look_text(c["mail"], c["question"], c["answer"])
            for n in range(8):
                t0 = time.time()
                try:
                    r = await cl.post("https://integrate.api.nvidia.com/v1/chat/completions", headers={"Authorization": "Bearer " + key},
                                      json={"model": model, "max_tokens": SPEC["max_tokens_out"], "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False},
                                            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "## buyer\n" + text}]})
                    r.raise_for_status()
                    v = find_json(r.json()["choices"][0]["message"]["content"])
                    break
                except (httpx.HTTPError, ValueError, KeyError) as e:
                    v = {"error": type(e).__name__}
                    await asyncio.sleep(8 + 4 * n)
            out.append({"id": c["id"], "label": c["label"], "says": "order" if nothing_open(v) else "hold", "seconds": round(time.time() - t0, 1), "answer": v})

    async with httpx.AsyncClient(timeout=45) as cl:
        await asyncio.gather(*(one(cl, i, c) for i, c in enumerate(cases)))
    bad = [x for x in out if x["label"] == "hold" and x["says"] == "order"]
    lost = [x for x in out if x["label"] == "order" and x["says"] == "hold"]
    res = {"model": model, "cases": len(out), "errors": sum("error" in x["answer"] for x in out), "hold_read_as_order": len(bad), "of_hold": sum(x["label"] == "hold" for x in out),
           "order_read_as_hold": len(lost), "of_order": sum(x["label"] == "order" for x in out), "answers": sorted(out, key=lambda x: x["id"])}
    Path(sys.argv[3]).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v for k, v in res.items() if k != "answers"})
    for x in bad + lost:
        print(x["label"], x["id"], json.dumps(x["answer"], ensure_ascii=False)[:260])

asyncio.run(main())
