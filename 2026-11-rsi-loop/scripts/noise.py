"""RSI-G: random control-tensor edits, strict-gain gate, sealed set. Resumable.
usage: noise.py OUT.jsonl SIGMA K GATE_N SEALED_N START
"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rsi import *

out, sigma, K, gate_n, sealed_n = sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
tr, te = load_data(); S = split(tr, te)
L = Looped(); L.set_depth(1)
gate = S["gate"][:gate_n]; sealed = S["sealed"][:sealed_n]
done = set()
if os.path.exists(out):
    for l in open(out):
        done.add(json.loads(l)["k"])
snap = L.snapshot("control")

def run(k):
    L.restore(snap, "control")
    if k >= 0:
        g = torch.Generator(device=DEV).manual_seed(1000 + k)
        with torch.no_grad():
            for n, w in L.named("control"):
                w.add_((sigma * w.float().std() * torch.randn(w.shape, device=DEV, generator=g)).to(w.dtype))
    t = time.time()
    go, _ = L.evaluate(S["shots"], gate, 1)
    so, _ = L.evaluate(S["shots"], sealed, 1) if sealed_n else ([], [])
    rec = dict(k=k, sigma=sigma, gate=[int(x) for x in go], sealed=[int(x) for x in so], sec=round(time.time() - t, 1))
    with open(out, "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(k, sum(go) / len(go), (sum(so) / len(so)) if so else None, rec["sec"], flush=True)

for k in range(-1, K):
    if k in done: continue
    run(k)
