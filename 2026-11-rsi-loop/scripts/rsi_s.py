"""RSI-S: gated vs ungated self-verified GSPO-style updates on Ouro-1.4B control tensors (o_proj, down_proj). One seed pilot.
usage: rsi_s.py ARM(gate|nogate) OUT.jsonl SEED GENS    Needs transformers 4.54.1 patches (as depth_ouro.py).
"""
import sys, os, time, json, random
sys.path.insert(0, '/tmp/claude-1000/tf454')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rsi import *
import transformers.cache_utils as cu
for nm in ('key_cache', 'value_cache'):
    setattr(cu.Cache, nm, property(lambda s, nm=nm: s.__dict__.setdefault('_' + nm, []), lambda s, v, nm=nm: s.__dict__.__setitem__('_' + nm, v)))
cu.Cache.get_mask_sizes = lambda self, cache_position, layer_idx=0: (self.get_seq_length(0) + cache_position.shape[0], 0)
from transformers import AutoModelForCausalLM, AutoTokenizer, AutoConfig

arm, out, seed, gens = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
STEPS, NPROB, NSAMP, LR, EPS_LO, EPS_HI = 4, 64, 4, 1e-6, 0.20, 0.28
P = '/home/garry/models/ouro/Ouro-1.4B'
tok = AutoTokenizer.from_pretrained(P, padding_side='left')
if tok.pad_token is None: tok.pad_token = tok.eos_token
cfg = AutoConfig.from_pretrained(P, trust_remote_code=True)
m = AutoModelForCausalLM.from_pretrained(P, config=cfg, torch_dtype=torch.bfloat16, trust_remote_code=True, attn_implementation='eager').to(DEV).eval()
m.config.total_ut_steps = STEPS; m.model.total_ut_steps = STEPS
tr, te = load_data(); S = split(tr, te)
gate_set = S["gate"][:64]
roll = S["roll"]
random.Random(seed).shuffle(roll)

ctrl = [(n, p) for n, p in m.named_parameters() if n.endswith("self_attn.o_proj.weight") or n.endswith("mlp.down_proj.weight")]
print("control tensors", len(ctrl), flush=True)
for p in m.parameters(): p.requires_grad_(False)
for _, p in ctrl: p.requires_grad_(True)
master = [p.detach().float().clone().requires_grad_(True) for _, p in ctrl]
opt = torch.optim.AdamW(master, lr=LR, weight_decay=0.0)

def gen(prompts, sample, bs=16, max_new=256):
    res = []
    for b0 in range(0, len(prompts), bs):
        enc = tok(prompts[b0:b0 + bs], return_tensors='pt', padding=True).to(DEV)
        kw = dict(max_new_tokens=max_new, pad_token_id=tok.pad_token_id, stop_strings=["\n\nQuestion"], tokenizer=tok)
        kw.update(dict(do_sample=True, temperature=0.8, top_p=1.0, top_k=0) if sample else dict(do_sample=False))
        with torch.no_grad():
            o = m.generate(**enc, **kw)
        g = o[:, enc["input_ids"].shape[1]:]
        for k in range(g.shape[0]):
            ids = g[k].tolist()
            if tok.pad_token_id in ids and tok.pad_token_id != tok.eos_token_id:
                ids = ids[:ids.index(tok.pad_token_id)]
            res.append((tok(prompts[b0 + k], add_special_tokens=False)["input_ids"], ids, tok.decode(ids, skip_special_tokens=True)))
        torch.cuda.empty_cache()
    return res

def gate_acc():
    r = gen([prompt_for(S["shots"], i["question"]) for i in gate_set], False)
    return sum(correct(t, i["answer"]) for (_, _, t), i in zip(r, gate_set)) / len(gate_set)

def seq_logp(pids, gids):
    ids = torch.tensor([pids + gids], device=DEV)
    lg = m(input_ids=ids, use_cache=False).logits[0, len(pids) - 1:-1].float()
    lp = torch.log_softmax(lg, -1).gather(-1, torch.tensor(gids, device=DEV)[:, None])[:, 0]
    return lp.mean()  # length-normalised sequence log-prob

def log(rec):
    open(out, "a").write(json.dumps(rec) + "\n"); print(rec, flush=True)

cur = gate_acc(); log(dict(arm=arm, seed=seed, gen=0, gate=cur))
for g in range(1, gens + 1):
    t0 = time.time()
    probs = roll[(g - 1) * NPROB: g * NPROB]
    prompts = [prompt_for(S["shots"], i["question"]) for i in probs for _ in range(NSAMP)]
    torch.manual_seed(seed * 100 + g)
    samples = gen(prompts, True)
    rewards = [float(correct(t, probs[j // NSAMP]["answer"])) for j, (_, _, t) in enumerate(samples)]
    backup = [p.detach().clone() for _, p in ctrl]
    # old log-probs (no grad), then one clipped update on groups with reward variance
    use = []
    for j in range(len(probs)):
        r = rewards[j * NSAMP:(j + 1) * NSAMP]
        if max(r) == min(r): continue
        mu = sum(r) / NSAMP; sd = (sum((x - mu) ** 2 for x in r) / NSAMP) ** 0.5
        for k in range(NSAMP):
            pids, gids, _ = samples[j * NSAMP + k]
            if gids: use.append((pids, gids, (r[k] - mu) / (sd + 1e-6)))
    loss_tot = 0.0
    if use:
        with torch.no_grad():
            old = [seq_logp(a, b).item() for a, b, _ in use]
        opt.zero_grad()
        for (pids, gids, adv), o in zip(use, old):
            ratio = torch.exp(seq_logp(pids, gids) - o)
            clipped = torch.clamp(ratio, 1 - EPS_LO, 1 + EPS_HI)
            loss = -torch.min(ratio * adv, clipped * adv) / len(use)
            loss.backward(); loss_tot += float(loss)
        for (_, p), mp in zip(ctrl, master):
            mp.grad = p.grad.float(); p.grad = None
        opt.step()
        with torch.no_grad():
            for (_, p), mp in zip(ctrl, master): p.copy_(mp.to(p.dtype))
        torch.cuda.empty_cache()
    new = gate_acc()
    kept = True
    if arm == "gate" and not (new > cur):
        with torch.no_grad():
            for (_, p), b, mp in zip(ctrl, backup, master):
                p.copy_(b); mp.data.copy_(b.float())
        kept = False
    else:
        cur = new
    log(dict(arm=arm, seed=seed, gen=g, reward_mean=sum(rewards) / len(rewards), n_used=len(use), loss=loss_tot, gate_after=new, kept=kept, sec=round(time.time() - t0, 1)))

# final sealed evaluation at steps 4 and 6
items = S["sealed"][:300]
for steps in (4, 6):
    m.config.total_ut_steps = steps; m.model.total_ut_steps = steps
    r = gen([prompt_for(S["shots"], i["question"]) for i in items], False)
    ok = [int(correct(t, i["answer"])) for (_, _, t), i in zip(r, items)]
    log(dict(arm=arm, seed=seed, final_steps=steps, ok=ok, acc=sum(ok) / len(ok)))
