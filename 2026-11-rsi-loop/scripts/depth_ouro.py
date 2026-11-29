"""RSI-D (Ouro-1.4B, remote code approved by owner): sealed-set sweep over recurrent steps. usage: depth_ouro.py OUT.jsonl N"""
import sys, os, time, json
sys.path.insert(0, '/tmp/claude-1000/tf454')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rsi import *
import transformers.cache_utils as cu
for nm in ('key_cache', 'value_cache'):
    setattr(cu.Cache, nm, property(lambda s, nm=nm: s.__dict__.setdefault('_' + nm, []), lambda s, v, nm=nm: s.__dict__.__setitem__('_' + nm, v)))
cu.Cache.get_mask_sizes = lambda self, cache_position, layer_idx=0: (self.get_seq_length(0) + cache_position.shape[0], 0)
from transformers import AutoModelForCausalLM, AutoTokenizer, AutoConfig
out, n = sys.argv[1], int(sys.argv[2])
P = '/home/garry/models/ouro/Ouro-1.4B'
tok = AutoTokenizer.from_pretrained(P, padding_side='left')
if tok.pad_token is None: tok.pad_token = tok.eos_token
cfg = AutoConfig.from_pretrained(P, trust_remote_code=True)
m = AutoModelForCausalLM.from_pretrained(P, config=cfg, torch_dtype=torch.bfloat16, trust_remote_code=True, attn_implementation='eager').to(DEV).eval()
tr, te = load_data(); S = split(tr, te); items = S["sealed"][:n]
prompts = [prompt_for(S["shots"], i["question"]) for i in items]
for steps in (4, 2, 6, 8):
    m.config.total_ut_steps = steps; m.model.total_ut_steps = steps
    t = time.time(); outs = []
    for b0 in range(0, len(prompts), 16):
        enc = tok(prompts[b0:b0 + 16], return_tensors='pt', padding=True).to(DEV)
        with torch.no_grad():
            o = m.generate(**enc, max_new_tokens=256, do_sample=False, pad_token_id=tok.pad_token_id, stop_strings=["\n\nQuestion"], tokenizer=tok)
        outs += tok.batch_decode(o[:, enc['input_ids'].shape[1]:], skip_special_tokens=True)
        torch.cuda.empty_cache()
    ok = [correct(t_, i["answer"]) for t_, i in zip(outs, items)]
    loops = [Looped.repeat_loop(t_) for t_ in outs]
    open(out, "a").write(json.dumps(dict(model="ouro-1.4b", depth=steps, ok=[int(x) for x in ok], loops=[int(x) for x in loops], sec=round(time.time() - t, 1))) + "\n")
    print(steps, acc(ok), sum(loops) / len(loops), flush=True)
