"""What our word rules alone make of the same mails, for comparison with the second look. An approximation: the price check and the look at newer mails are left out.

python scripts/word_rules_alone.py evals/second_look/fresh.json"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from operator_agent.client_market import AGAINST  # noqa: E402
from operator_agent.mailtext import business_only, clear_yes, conditional, new_part, plain_yes, points_to_mail, start_wish, who_decides  # noqa: E402

got = []
for x in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")):
    m, a = x["mail"], x["answer"]
    back = points_to_mail(a) and not clear_yes(a) or len(a.split()) < 4 and not clear_yes(a)
    t = business_only(start_wish(new_part(m))[0]) if back else start_wish(a)[0]
    ok = not who_decides(t) and not conditional(t) and (plain_yes(t) or clear_yes(t)) and not AGAINST.search(m)
    got.append((x["label"], "order" if ok else "hold"))
print("hold read as order", got.count(("hold", "order")), "of", sum(a == "hold" for a, _ in got), "| order read as hold", got.count(("order", "hold")), "of", sum(a == "order" for a, _ in got))
