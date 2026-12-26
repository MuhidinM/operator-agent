# One restart, line by line

Made by `scripts/show_restart.py`. A fixed stand-in answers instead of a model, so that the program can be killed at a chosen moment. `trace.jsonl` has the same form as in `traces/`.

The order for p01 left, the market took it, and the program was killed before it could mark the action as done.

| `id` | What happened |
|---|---|
| 334 | The order leaves and the market takes it. Here the program dies: the action is not marked as done |
| 337 | After the restart: the rules are read again for the same action, `r1/p01/submit_order/in-0062`, with `"recovering": true` |
| 338 | The market is called again with the same key and gives the first order back: `{"order_id": "order-1", "prospect": "p01", "product": "backlog-sprint", "price": 1200.0, "at": "2027-01-06T03:00:00+00:00", "status": "accepted"}` |
| 339 | The action is written down as done |

At the end of the four weeks the market holds **1 order for p01**, 14 of 14 companies ended right, and 0 rules were broken.
