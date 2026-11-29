# RSI-LOOP: does a self-verified, strict-gain recipe for editing loop-control weights hold up under a proper control set?

Tests the theory in [eelbaz/Recursive-Self-Improving-Loopers](https://github.com/eelbaz/Recursive-Self-Improving-Loopers)
("rse_looper", model Ex0bit/Inkblot-2-mini), not its code. An AI agent (Claude Code, working for the owner) designed and runs it.
Local only, no API spend.

## 1. Question

The repo claims four things: (1) pushing a looped model past its default loop depth makes it collapse (3.1% accuracy, 95% repeat loops);
(2) a closed-form, label-free edit of loop-control weights repairs this; (3) four self-verified generations with no external teacher
improve it further; (4) each update is kept only if it strictly gains on 64 hidden problems. Its benchmark samples are n = 32 to 128 and it
has had no independent reproduction. I could not run the repo's model (26.4B, NVFP4, needs Blackwell kernels; this is an AMD Strix Halo),
so I test the theory on smaller local stand-ins.

## 2. Parts

- **RSI-G (the gate).** Does a strict-gain gate on a small hidden set mostly accept noise? Qwen3-0.6B-Base, GSM8K.
- **RSI-D (depth).** Is the collapse past default depth general? Qwen3-0.6B-Base with a looped block (never trained to loop) against
  ByteDance Ouro-1.4B (trained looped, 4 steps). Descriptive.
- **RSI-S (self-training), built after RSI-G.** On Ouro-1.4B, does gated self-verified GSPO on its loop-adjacent weights improve
  GSM8K at depths 4 and 6, and does the gate matter? Two arms (gate on, gate off), 2 seeds.

## 3. Method, RSI-G

Model: Qwen3-0.6B-Base, bf16, eager attention, one-exemplar prompt, greedy, 256 new tokens, GSM8K, deterministic grader (`#### N`).
Splits (seed 1): gate pool = 128 train problems; sealed = first 300 test problems; nothing else touches either.
A *candidate* is a random edit: every o_proj and down_proj in layers 8 to 19 (24 tensors) gets `W += sigma * std(W) * N(0,1)`, seed 1000+k.
Sigma = 0.02, chosen by the pilot rule (below). 48 candidates plus the unedited baseline. Every candidate is scored on the whole gate pool and
the whole sealed set, so any gate size can be simulated afterwards: gate sizes 32 (4 disjoint subsets of the pool), 64 (2), 128 (1).
A candidate passes a gate if its gate-subset accuracy is **strictly above the unedited model's on the same subset** (the repo's rule).

Measures: acceptance rate by gate size; for accepted candidates, mean gate gain, mean sealed gain, and their difference (selection bias);
all candidates' mean sealed gain (the truth for a random edit). Bootstrap 95% intervals over candidates (10,000, seed 1).

Predictions:
- H1: at gate size 32, at least 20% of random edits pass the strict-gain gate.
- H2: the mean sealed gain of accepted edits is not above zero (interval includes zero).
- H3: the gap (gate gain minus sealed gain) of accepted edits shrinks as gate size grows (32 > 64 > 128).

Pilot rule: sigma from {0.02, 0.05, 0.1}, 2 candidates each on 64 gate problems; take the largest sigma whose median absolute change is at most 5 points.
Pilot result: baseline 59.4%; sigma 0.02 changes 0.0 and -4.7; 0.05 changes +4.7 and -9.4; 0.1 changes -9.4 and -20.3. Chosen: 0.02.

## 4. RSI-D and RSI-S

RSI-D: GSM8K, one exemplar, greedy, loop depth swept. Feasibility sweep done (n = 32): Qwen retrofit p=1/2/3 on 128 problems: 52%, 5%, 0%
(repeat loops 0, 2, 38%); Ouro steps 2/4/6/8 on 32 problems: 22%, 81%, 75%, 66% (no repeat loops). Final numbers use the sealed set.
RSI-S design is written after RSI-G finishes, in the amendment log, before any RSI-S run.

## 5. Limits

Retrofit looping on Qwen is not the repo's trained looping; Ouro has no cross-pass gating like Inkling's. Small models, GSM8K only, one
prompt. The closed-form edit (FP-Solve) was tried on Qwen and did not transfer (see amendment log); it was not run on Ouro because
Ouro shows no collapse for it to repair. The result says nothing directly about Inkling-2-Mini or the repo's reported numbers.

## 6. Cost

No API spend. RSI-G about 4 GPU hours. Sealed set and gate pool are fixed before any candidate is scored.

## Amendment log

- 2026-11-28: design written. Pilot done (sigma). Earlier same day: closed-form edit on the Qwen retrofit tried with ridge strengths 0.01 to 30 on
  64 to 128 gate-pool problems; it did not repair p=2 (0 to 3%) and damaged p=1 (0 to 39% against 52%). Dropped for Ouro. Inkling-2-Mini download stopped:
  checkpoint is NVFP4, transformers' loader needs sm100+, bf16 would be 52 GB.
- 2026-11-28 (after RSI-G, before any RSI-S run): **RSI-G result** supports H1 to H3 (see `results/noise_analysis.json`). **RSI-D** runs now: sealed first 300
  test problems, Qwen retrofit p=1..3 and Ouro steps 4/2/6/8, greedy, one exemplar (`scripts/depth_qwen.py`, `scripts/depth_ouro.py`).
  **RSI-S design, cut to a one-seed pilot.** Reason: RSI-G showed single random edits move the sealed score by up to 3 points and one n=300 run has a
  standard error of about 2.8 points, so two seeds per arm could not detect a plausible gain either; I will not claim more than the data can carry.
  Model Ouro-1.4B at 4 recurrent steps. Trainable: the 24 layers' o_proj and down_proj only (the same control tensors as RSI-G). Four generations per arm.
  Each generation: 64 problems from the rollout pool, 4 samples each (temperature 0.8), reward 1 if the `#### N` answer matches the label, group-normalised
  advantage, GSPO-style sequence ratio with clip 0.20/0.28, one step, AdamW lr 1e-6 (no extra bonus term). Arm A (gate on): keep the update only if
  accuracy on a fixed 64-problem hidden gate set is strictly above the current model's, else revert. Arm B (gate off): always keep. One seed per arm.
  Final: sealed first 300 test problems at steps 4 and 6, compared with the untrained model from RSI-D. Stated detection limit: differences under about
  5 points cannot be told from noise; I will report anything smaller as "not distinguishable". Labels are used for the reward (the repo's "self-verified"
  is a verifier too); this is stated as a limit. Estimated 3.5 GPU hours.
