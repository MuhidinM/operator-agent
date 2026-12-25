"""The real relay program against a stand-in for Sim Hours on this computer: real models, real process, killed in the middle of an event.

python scripts/try_relay.py --env <file with NVIDIA_API_KEY>       takes about a minute; ends with what happened
"""
import argparse, asyncio, os, subprocess, sys, tempfile, time
from collections import Counter
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from market.market import Market
from market.server import app_for
from operator_agent.relay import settings
from test_relay import START, Hours, tick


async def serve(app, port):
    s = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    task = asyncio.create_task(s.serve())
    while not s.started:
        await asyncio.sleep(0.05)

    async def close():
        s.should_exit = True
        await task
    return close


async def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--env"); a = ap.parse_args()
    h, m, name = Hours(), Market(), f"try-{int(time.time())}"
    close = [await serve(h.app, 47821), await serve(app_for(m, "t"), 47822)]
    env = os.environ | {"RELAY_URL": "http://127.0.0.1:47821/api/mcp/relay", "RELAY_KEY": "k", "NVIDIA_API_KEY": settings(a.env)["NVIDIA_API_KEY"], "PYTHONUTF8": "1"}
    start = lambda: subprocess.Popen([sys.executable, "-m", "operator_agent.relay", "--name", name], cwd=ROOT, env=env)
    p = start()
    try:
        print("describe:", (await h.call("describe", {}, kind="health"))["output"]["products"])
        world = {"mcp_url": "http://127.0.0.1:47822/mcp", "operator_token": "t", "expires_at": "2027-02-01T00:00:00Z"}
        print("start:", (await h.call("start_session", START | {"world": world}))["output"])
        event, t = asyncio.create_task(h.call("deliver", tick())), time.time()
        while not any(c["tool"] == "mail_send" for c in m.calls):
            await asyncio.sleep(0.02)
        p.kill(); p.wait()
        before = sum(c["tool"] == "mail_send" for c in m.calls)
        print(f"killed after {time.time() - t:.1f} s, with {before} mail calls made")
        event.cancel()
        p = start()
        again = await h.call("deliver", tick())
        await asyncio.sleep(0.5)
        print("same event again:", again["output"]["status"], again["output"]["summary"][:200])
        first = Counter(x["direction"] == "to_prospect" for s in m.state.values() for x in s["mails"])[True]
        most = max(sum(x["direction"] == "to_prospect" for x in s["mails"]) for s in m.state.values())
        print("stop:", (await h.call("stop", {"stop_id": "s", "reason": "end", "virtual_now": START["virtual_now"]}))["output"])
        result = f"\n{'PASSED' if most == 1 else 'FAILED'}: {first} mails sent, at most {most} to one person"
    finally:
        p.kill()
        p.wait()
        for c in close:
            await c()
    print(result)

asyncio.run(main())
