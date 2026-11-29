"""RSI-D (Qwen retrofit): sealed-set depth sweep. usage: depth_qwen.py OUT.jsonl N"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rsi import *
out, n = sys.argv[1], int(sys.argv[2])
tr, te = load_data(); S = split(tr, te); items = S["sealed"][:n]
L = Looped()
for p in (1, 2, 3):
    t = time.time()
    ok, loops = L.evaluate(S["shots"], items, p)
    open(out, "a").write(json.dumps(dict(model="qwen3-0.6b-base-retrofit", depth=p, ok=[int(x) for x in ok], loops=[int(x) for x in loops], sec=round(time.time() - t, 1))) + "\n")
    print(p, acc(ok), sum(loops) / len(loops), flush=True)
