"""Shared library for RSI-LOOP: looped Qwen3-0.6B-Base, GSM8K grading, FP-Solve and a GSPO generation.

Python 3, torch ROCm. Run scripts with the comfyui venv python.
"""
import copy, json, math, os, random, re, time
import torch
import torch.nn as nn
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = "Qwen/Qwen3-0.6B-Base"
CORE_START, CORE_END = 8, 20          # layers 8..19 are the looped block (12 layers)
PMAX = 4
DEV = "cuda"

SHOTS = [0, 1, 2, 3]  # indices into data/shots.json


def clean(ans):
    return re.sub(r"<<.*?>>", "", ans)


def load_data():
    tr = [json.loads(l) for l in open(f"{ROOT}/data/train.jsonl")]
    te = [json.loads(l) for l in open(f"{ROOT}/data/test.jsonl")]
    return tr, te


def split(tr, te):
    """Fixed splits. shots: 4 train problems; gate pool 256; rollout pool; sealed = first 500 of test."""
    rng = random.Random(1)
    idx = list(range(len(tr)))
    rng.shuffle(idx)
    shots = [tr[i] for i in idx[:1]]
    gate = [tr[i] for i in idx[4:4 + 256]]
    fp = [tr[i] for i in idx[260:260 + 48]]
    roll = [tr[i] for i in idx[308:]]
    return dict(shots=shots, gate=gate, fp=fp, roll=roll, sealed=te[:500])


def prefix(shots):
    return "".join(f"Question: {s['question']}\nAnswer: {clean(s['answer'])}\n\n" for s in shots)


def prompt_for(shots, q):
    return prefix(shots) + f"Question: {q}\nAnswer:"


NUM = re.compile(r"####\s*\$?\s*(-?[\d,]*\.?\d+)")


def parse(text):
    m = NUM.search(text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def gold(ans):
    return float(ans.split("####")[-1].strip().replace(",", ""))


def correct(text, ans):
    p = parse(text)
    return p is not None and abs(p - gold(ans)) < 1e-4


class Looped:
    def __init__(self):
        self.tok = AutoTokenizer.from_pretrained(MODEL, padding_side="left")
        self.m = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.bfloat16, attn_implementation="eager").to(DEV).eval()
        base = self.m.model.layers
        self.n_layers = len(base)
        # visit modules share parameters with the originals but have their own layer_idx (separate KV slots)
        self.visits = {}
        pre = list(base[:CORE_START])
        post = list(base[CORE_END:])
        core = list(base[CORE_START:CORE_END])
        seq = list(pre)
        self.core_params = [p for l in core for p in l.parameters()]
        for pas in range(PMAX):
            for l in core:
                if pas == 0:
                    seq.append(l)
                else:
                    memo = {id(p): p for p in l.parameters()}
                    c = copy.deepcopy(l, memo)
                    seq.append(c)
        seq += post
        self.all_visits = seq
        self.pre_n, self.core_n, self.post_n = len(pre), len(core), len(post)
        self.cfg = self.m.config
        self.base_layer_types = list(getattr(self.cfg, "layer_types", None) or ["full_attention"] * self.n_layers)
        self.set_depth(1)

    def set_depth(self, p):
        v = self.all_visits
        vis = v[: self.pre_n + p * self.core_n] + v[self.pre_n + PMAX * self.core_n:]
        for i, l in enumerate(vis):
            l.self_attn.layer_idx = i
            if hasattr(l, "layer_idx"):
                l.layer_idx = i
        self.m.model.layers = nn.ModuleList(vis)
        self.cfg.num_hidden_layers = len(vis)
        if hasattr(self.cfg, "layer_types"):
            self.cfg.layer_types = ["full_attention"] * len(vis)
        self.p = p

    # ---- named control / random tensors (only the shared originals) ----
    def named(self, kind):
        out = []
        # use the first copy of the core (always the original modules)
        core = self.all_visits[self.pre_n: self.pre_n + self.core_n]
        for j, l in enumerate(core):
            if kind == "control":
                out += [(f"L{CORE_START+j}.o_proj", l.self_attn.o_proj.weight), (f"L{CORE_START+j}.down_proj", l.mlp.down_proj.weight)]
            else:  # random: same-shape non-control tensors (q_proj matches o_proj size, up_proj matches down_proj size)
                out += [(f"L{CORE_START+j}.q_proj", l.self_attn.q_proj.weight), (f"L{CORE_START+j}.up_proj", l.mlp.up_proj.weight)]
        return out

    def snapshot(self, kind):
        return {n: w.detach().clone() for n, w in self.named(kind)}

    def restore(self, snap, kind):
        with torch.no_grad():
            for n, w in self.named(kind):
                w.copy_(snap[n])

    # ---- generation ----
    @torch.no_grad()
    def generate(self, prompts, p, sample=False, n=1, max_new=256, bs=128, temp=0.8, seed=0):
        self.set_depth(p)
        outs = []
        flat = [x for x in prompts for _ in range(n)]
        order = sorted(range(len(flat)), key=lambda i: len(flat[i]))
        res = [None] * len(flat)
        g = torch.Generator(device=DEV).manual_seed(seed)
        for b in range(0, len(order), bs):
            ids = order[b:b + bs]
            enc = self.tok([flat[i] for i in ids], return_tensors="pt", padding=True).to(DEV)
            kw = dict(max_new_tokens=max_new, pad_token_id=self.tok.pad_token_id, stop_strings=["\n\nQuestion"], tokenizer=self.tok)
            if sample:
                kw.update(do_sample=True, temperature=temp, top_p=1.0, top_k=0)
            else:
                kw.update(do_sample=False)
            torch.manual_seed(seed * 1000 + b)
            o = self.m.generate(**enc, **kw)
            gen = o[:, enc["input_ids"].shape[1]:]
            for k, i in enumerate(ids):
                res[i] = (gen[k].tolist(), self.tok.decode(gen[k], skip_special_tokens=True))
        return res

    def evaluate(self, shots, items, p, **kw):
        prompts = [prompt_for(shots, it["question"]) for it in items]
        r = self.generate(prompts, p, **kw)
        ok = [correct(t, it["answer"]) for (_, t), it in zip(r, items)]
        loops = [self.repeat_loop(t) for _, t in r]
        return ok, loops

    @staticmethod
    def repeat_loop(text):
        w = text.split()
        if len(w) < 40:
            return False
        tail = w[-40:]
        return len(set(tail)) <= 8


def acc(ok):
    return sum(ok) / len(ok)


# ---------------------------------------------------------------- FP-Solve (closed-form, no backprop, no labels)
def _batches(items, bs):
    for i in range(0, len(items), bs):
        yield items[i:i + bs]


@torch.no_grad()
def fp_solve(L, S, solve_depth=3, lam=1e-2, bs=8, log=print):
    """Sequential ridge solve. For each control matrix W (o_proj, down_proj) of each looped layer,
    find W' so that the matrix applied to its *looped-pass inputs* (passes 2..solve_depth) reproduces what
    the *native one-pass network* emitted at the same token positions. Targets come from the unedited p=1 network.
    W' = argmin sum_v ||X_v W'^T - T||^2 + lam*tr(G)/d * ||W' - W||^2 ; closed form, Cholesky, fp32."""
    tok = L.tok
    prompts = [prompt_for(S["shots"], it["question"]) for it in S["fp"]]
    mats = []
    core = L.all_visits[L.pre_n: L.pre_n + L.core_n]
    mods = lambda l: (l.self_attn.o_proj, l.mlp.down_proj)

    # targets from the original p=1 network
    L.set_depth(1)
    T = {}
    def rec(key):
        def h(mod, inp, out):
            T[key].append(out.detach()[cur_mask].float())
        return h
    batches = list(_batches(prompts, bs))
    for j in range(L.core_n):
        for mi in range(2):
            T[(j, mi)] = []
    for b in batches:
        enc = tok(b, return_tensors="pt", padding=True).to(DEV)
        cur_mask = enc["attention_mask"].bool()
        hs = []
        for j, l in enumerate(core):
            for mi, mod in enumerate(mods(l)):
                hs.append(mod.register_forward_hook(rec((j, mi))))
        L.m(**enc, use_cache=False)
        for h in hs: h.remove()
    Tcat = {k: torch.cat(v, 0) for k, v in T.items()}
    del T

    L.set_depth(solve_depth)
    for j in range(L.core_n):
        for mi in range(2):
            d_in = mods(core[j])[mi].weight.shape[1]
            G = torch.zeros(d_in, d_in, device=DEV, dtype=torch.float32)
            XT = torch.zeros(d_in, Tcat[(j, mi)].shape[1], device=DEV, dtype=torch.float32)
            off = 0
            for b in batches:
                enc = tok(b, return_tensors="pt", padding=True).to(DEV)
                m_ = enc["attention_mask"].bool()
                n = int(m_.sum())
                tgt = Tcat[(j, mi)][off:off + n]; off += n
                xs = []
                hs = []
                for pas in range(solve_depth):
                    mod = mods(L.all_visits[L.pre_n + pas * L.core_n + j])[mi]
                    hs.append(mod.register_forward_hook(lambda mod_, inp, out, xs=xs: xs.append(inp[0].detach()[m_].float())))
                L.m(**enc, use_cache=False)
                for h in hs: h.remove()
                for X in xs:                       # passes 1..solve_depth (pass 1 anchors to identity)
                    G += X.T @ X
                    XT += X.T @ tgt
                del xs
            W = mods(core[j])[mi].weight
            reg = lam * G.diagonal().mean()
            A = G + reg * torch.eye(d_in, device=DEV)
            B = XT + reg * W.float().T
            Lc = torch.linalg.cholesky(A)
            Wn = torch.cholesky_solve(B, Lc).T
            rel = float((Wn - W.float()).norm() / W.float().norm())
            W.copy_(Wn.to(W.dtype))
            log(f"  L{CORE_START + j} {'o_proj' if mi == 0 else 'down_proj'} rel change {rel:.4f}")
    L.set_depth(1)
