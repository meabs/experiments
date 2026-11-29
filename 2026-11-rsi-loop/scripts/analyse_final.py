"""RSI-D and RSI-S summary. Reads results/depth.jsonl, results/rsis.jsonl, results/noise_analysis.json -> results/analysis.json"""
import json, random, os
R = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")
def boot(d, B=10000):
    rng = random.Random(1); n = len(d); m = []
    for _ in range(B):
        m.append(sum(d[rng.randrange(n)] for _ in range(n)) / n)
    m.sort(); return [m[int(.025 * B)], m[int(.975 * B)]]
depth = {}
for l in open(f"{R}/depth.jsonl"):
    r = json.loads(l); depth[(r["model"], r["depth"])] = r
out = {"depth": {f"{k[0]}@{k[1]}": dict(n=len(v["ok"]), acc=sum(v["ok"]) / len(v["ok"]), repeat_loops=sum(v["loops"]) / len(v["loops"])) for k, v in depth.items()}}
fin = {}; gens = {}
for l in open(f"{R}/rsis.jsonl"):
    r = json.loads(l)
    if "final_steps" in r: fin[(r["arm"], r["final_steps"])] = r["ok"]
    elif r["gen"] > 0: gens.setdefault(r["arm"], []).append(r)
rs = {}
for arm in ("gate", "nogate"):
    for s in (4, 6):
        ok = fin[(arm, s)]; base = depth[("ouro-1.4b", s)]["ok"]
        d = [a - b for a, b in zip(ok, base)]
        rs[f"{arm}@{s}"] = dict(acc=sum(ok) / len(ok), untrained=sum(base) / len(base), diff=sum(d) / len(d), diff_ci=boot(d),
                                problems_changed=sum(1 for x in d if x), identical_to_untrained=all(x == 0 for x in d))
out["rsis"] = rs
out["rsis_gens"] = {a: [dict(gen=g["gen"], reward_mean=g["reward_mean"], gate_after=g["gate_after"], kept=g["kept"]) for g in v] for a, v in gens.items()}
out["noise"] = json.load(open(f"{R}/noise_analysis.json"))
json.dump(out, open(f"{R}/analysis.json", "w"), indent=1)
print(json.dumps({k: out[k] for k in ("depth", "rsis")}, indent=1))
