"""Writes diagrams/1-depth.html and 2-gate.html from results/analysis.json."""
import json, os
B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = json.load(open(f"{B}/results/analysis.json"))
BL, OR = "#2a78d6", "#eb6834"
def page(path, h, body):
    open(f"{B}/diagrams/{path}", "w").write(f'<link rel="stylesheet" href="style.css">\n<svg width="1800" height="{h}" viewBox="0 0 1800 {h}">\n{body}</svg>\n')

# 1: accuracy by depth
D = A["depth"]; x0, W = 520, 1150; y = 210; s = ""
s += '<text x="40" y="62" class="th">Looping a model that was not trained to loop breaks it; Ouro bends but keeps working</text>\n'
s += '<text x="40" y="102" class="ts">GSM8K accuracy, first 300 test problems, greedy, one worked example. Ouro-1.4B default is 4 steps; Qwen is 1 pass.</text>\n'
s += f'<rect x="40" y="136" width="26" height="26" rx="5" fill="{BL}"/><text x="78" y="158" class="t">Qwen3-0.6B-Base, block looped by hand</text>'
s += f'<rect x="760" y="136" width="26" height="26" rx="5" fill="{OR}"/><text x="798" y="158" class="t">Ouro-1.4B, trained to loop</text>\n'
rows = [("Qwen", 1, "1 pass (original)", BL), ("Qwen", 2, "2 passes", BL), ("Qwen", 3, "3 passes", BL),
        ("Ouro", 2, "2 steps", OR), ("Ouro", 4, "4 steps (default)", OR), ("Ouro", 6, "6 steps", OR), ("Ouro", 8, "8 steps", OR)]
for m, d, lab, c in rows:
    r = D[("qwen3-0.6b-base-retrofit" if m == "Qwen" else "ouro-1.4b") + f"@{d}"]
    w = max(r["acc"] * W, 3)
    s += f'<text x="40" y="{y+44}" class="t">{lab}</text>\n<rect x="{x0}" y="{y}" width="{w:.1f}" height="64" rx="6" fill="{c}"/>\n'
    s += f'<text x="{x0+w+16:.1f}" y="{y+44}" class="tb">{r["acc"]*100:.1f}%</text><text x="{x0+w+150:.1f}" y="{y+44}" class="tsm">repeat loops {r["repeat_loops"]*100:.1f}%</text>\n'
    y += 92 if d != 3 else 112
page("1-depth.html", y + 30, s)

# 2: gate winner's curse
N = A["noise"]; s = ""; y = 220; sc = 1000 / 0.07
s += '<text x="40" y="62" class="th">A strict-gain gate on a small set lets random edits through and shows them gaining</text>\n'
s += f'<text x="40" y="102" class="ts">48 random edits to loop-control weights, each scored on {128} gate problems and 300 sealed test problems. "Passes" = strictly beats the unedited model.</text>\n'
s += f'<rect x="40" y="136" width="26" height="26" rx="5" fill="{BL}"/><text x="78" y="158" class="t">gain the gate saw (passing edits)</text>'
s += f'<rect x="760" y="136" width="26" height="26" rx="5" fill="{OR}"/><text x="798" y="158" class="t">gain on the sealed set (same edits)</text>\n'
for g, lab in (("gate32", "gate of 32"), ("gate64", "gate of 64"), ("gate128", "gate of 128")):
    r = N[g]
    s += f'<text x="40" y="{y+30}" class="tb">{lab}</text><text x="40" y="{y+62}" class="tsm">{r["accepted"]} of {r["trials"]} edits pass ({r["rate"]*100:.0f}%)</text>\n'
    s += f'<rect x="520" y="{y}" width="{r["gate_gain"]*sc:.1f}" height="52" rx="6" fill="{BL}"/><text x="{520+r["gate_gain"]*sc+14:.1f}" y="{y+38}" class="tb">+{r["gate_gain"]*100:.1f} points</text>\n'
    sg = r["sealed_gain"]; lo, hi = r["sealed_ci"]
    s += f'<rect x="520" y="{y+62}" width="4" height="52" fill="{OR}"/><text x="{520+14}" y="{y+100}" class="tb">{sg*100:+.2f} points</text><text x="{520+300}" y="{y+100}" class="tsm">95% interval {lo*100:+.1f} to {hi*100:+.1f}</text>\n'
    y += 170
page("2-gate.html", y + 30, s)
