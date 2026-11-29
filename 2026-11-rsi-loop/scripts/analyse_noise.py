"""Analyse RSI-G: gate sizes 32/64/128 simulated from the 128-problem gate pool. python3 -I analyse_noise.py results/noise.jsonl"""
import json, random, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
base = next(r for r in rows if r["k"] == -1)
cands = [r for r in rows if r["k"] >= 0]
ns = len(base["sealed"])
bs = sum(base["sealed"]) / ns
rng = random.Random(1)

def boot(xs, f=lambda v: sum(v) / len(v), B=10000):
    if not xs: return None
    ms = sorted(f([xs[rng.randrange(len(xs))] for _ in xs]) for _ in range(B))
    return [round(ms[int(.025 * B)], 4), round(ms[int(.975 * B)], 4)]

out = {"n_candidates": len(cands), "baseline_gate": sum(base["gate"]) / len(base["gate"]), "baseline_sealed": bs, "sealed_n": ns}
sd = [sum(c["sealed"]) / ns - bs for c in cands]
out["all_sealed_gain"] = {"mean": round(sum(sd) / len(sd), 4), "ci": boot(sd), "min": round(min(sd), 4), "max": round(max(sd), 4)}
out["sealed_gain_gt0"] = sum(d > 0 for d in sd)
for size in (32, 64, 128):
    trials = []
    for s in range(0, 128, size):
        bg = sum(base["gate"][s:s + size]) / size
        for c in cands:
            g = sum(c["gate"][s:s + size]) / size - bg
            trials.append(dict(k=c["k"], gate=g, sealed=sum(c["sealed"]) / ns - bs, acc=g > 0))
    acc = [t for t in trials if t["acc"]]
    r = {"trials": len(trials), "accepted": len(acc), "rate": round(len(acc) / len(trials), 4)}
    if acc:
        gg = [t["gate"] for t in acc]; ss = [t["sealed"] for t in acc]; gap = [a - b for a, b in zip(gg, ss)]
        r.update(gate_gain=round(sum(gg) / len(gg), 4), gate_ci=boot(gg), sealed_gain=round(sum(ss) / len(ss), 4), sealed_ci=boot(ss),
                 gap=round(sum(gap) / len(gap), 4), gap_ci=boot(gap), sealed_gain_gt0=sum(s > 0 for s in ss))
    out[f"gate{size}"] = r
json.dump(out, open("results/noise_analysis.json", "w"), indent=1)
print(json.dumps(out, indent=1))
