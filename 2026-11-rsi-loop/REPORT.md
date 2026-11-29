# RSI-LOOP: can you train a looped model by keeping only the updates that pass a small hidden test?

An AI agent (Claude Code, working for Garry Meaburn) designed and ran this experiment, locally, with no API spend. The owner asked for it and approved running Ouro's remote code, and asked for it to be run and published. He approved publishing it after reading the results.

The approach under test: take a model that reuses its layers in a loop, make small updates to the weights that control the loop, and keep an update only if it strictly beats the current model on a small set of hidden problems. Repeat. The idea came from a public project making this claim at 32 to 128 samples, but this report is about the approach and what it does, not that project or its code.

## Short answer

- **The keep-if-it-gains gate is weak at small sizes.** A strict-gain gate on 32 to 64 hidden problems passed 44% to 53% of *random, meaningless* edits and showed them gaining 3.7 to 5.4 points. On 300 sealed problems the same edits changed accuracy by about -0.15 points (every interval includes zero). Bigger gates shrink the illusion (2.5 points at 128) but do not remove it. A gain seen by a gate that size is weak evidence of improvement.
- **Looping deeper than a model was built for does not always break it.** A Qwen block looped by hand collapsed at once (45.3% at one pass, 1.3% at two, 0.0% at three). Ouro-1.4B, trained to loop, lost accuracy gradually past its default: 76.7% at 4 steps, 69.7% at 6, 63.7% at 8, with almost no repeat loops. Whether it collapses depends on whether the model was trained to loop.
- **Gated self-training on Ouro: no measurable effect.** One seed per arm, four generations. With the gate on, all four updates were rejected, so the model finished identical to the untrained one. With the gate off, accuracy was 75.0% (4 steps) and 70.0% (6 steps) against 76.7% and 69.7% untrained, differences of -1.7 and +0.3 points, intervals including zero. This pilot could only have detected a gain of about 5 points or more.

## What was tested

| Model | Why |
|---|---|
| Qwen3-0.6B-Base with layers 8 to 19 run up to 3 times, never trained to loop | cheap enough for 48 candidate edits |
| ByteDance Ouro-1.4B, 4 recurrent steps by design (remote code, approved by the owner) | a model actually trained to loop |

Both are small, so findings apply to small models. Task: GSM8K, one worked example, greedy decoding, up to 256 new tokens, a deterministic grader on `#### N`. Sealed set: the first 300 test problems, never used to select anything.

## RSI-G: how much does the gate let through? (Qwen)

48 random edits (`W += 0.02 * std(W) * noise` on all 24 o_proj and down_proj tensors in the looped block), each scored on a 128-problem gate pool and the 300 sealed problems. Gate sizes 32, 64 and 128 were simulated from disjoint subsets of the pool. Baseline: 52.3% gate pool, 45.3% sealed. A candidate passes if it strictly beats the unedited model on the same subset.

| Gate | Edits passing | Gain the gate saw | Sealed gain of the same edits | Gap |
|---|---|---|---|---|
| 32 | 84 of 192 (43.8%) | +5.4 (4.9 to 6.0) | -0.15 (-0.44 to +0.15) | 5.5 |
| 64 | 51 of 96 (53.1%) | +3.7 (3.2 to 4.3) | -0.18 (-0.54 to +0.19) | 3.9 |
| 128 | 31 of 48 (64.6%) | +2.5 (2.0 to 3.1) | -0.13 (-0.61 to +0.37) | 2.6 |

Points, with bootstrap 95% intervals (10,000 resamples, seed 1). Across all 48 edits the mean sealed change was -0.42 points (-0.84 to -0.02): random edits slightly hurt, and the gate still accepted about half.

- H1 (at least 20% pass at gate 32): **supported**, 43.8%.
- H2 (accepted edits' mean sealed gain is not above zero): **supported**.
- H3 (the gap shrinks as the gate grows): **supported**, 5.5 > 3.9 > 2.6.

Why it happens: a candidate only has to beat the baseline by one problem on a small set, and with that many draws some will by luck. Picking the winners then guarantees a gain that does not repeat on fresh problems. The larger the set, the smaller the luck.

Caveat: the three gate sizes reuse the same 48 edits and the same 128-problem pool, so they are correlated, and the intervals treat gate subsets as independent. They are too narrow by some unknown amount.

![gate](diagrams/png/2-gate.png)

## RSI-D: what happens when you loop deeper?

![depth](diagrams/png/1-depth.png)

Numbers are in `results/analysis.json`. The Qwen repeat-loop rate rose with depth (1.0%, 8.3%, 27.7%); Ouro's stayed under 1%. Ouro is best at its trained depth of 4 and loses ground in both directions (39.3% at 2 steps), so extra loops cost accuracy rather than adding to it.

## RSI-S: gated self-training on Ouro-1.4B (one-seed pilot)

Design (README, amendment log): the 48 o_proj and down_proj tensors trainable; four generations of 64 rollout problems times 4 samples; reward 1 for a correct `#### N`; group-normalised advantage; sequence-level clipped ratio (0.20/0.28); AdamW 1e-6. The gate-on arm keeps an update only if a fixed 64-problem gate set is strictly better; the gate-off arm keeps all. Final: 300 sealed problems at 4 and 6 steps.

| Arm | Steps 4 | Steps 6 | Updates kept |
|---|---|---|---|
| untrained (RSI-D) | 76.7% | 69.7% | n/a |
| gate on | 76.7% | 69.7% | 0 of 4 |
| gate off | 75.0% (-1.7; -4.7 to +1.3) | 70.0% (+0.3; -3.7 to +4.0) | 4 of 4 |

- The gate-on arm's outputs match the untrained model on all 300 problems at both depths. That also confirms the grader and decoding are deterministic.
- Gate-on mean reward per generation was 0.57, 0.64, 0.66, 0.68 even though its weights never changed. Each generation used different rollout problems, so a rising reward is not evidence of learning. Gate-off went 0.57, 0.59, 0.63, 0.65.
- The gate-off arm changed 23 and 35 of 300 answers (at steps 4 and 6), gaining 9 and losing 14 at steps 4, gaining 18 and losing 17 at steps 6.
- The logged loss is about zero by construction (on-policy, advantages sum to zero), so it says nothing.

## What this means

If you train by keeping only updates that pass a small hidden test, expect the test to wave through a lot of noise, and do not read a gain on that test as a gain. Use a sealed set that nothing selects on, and a gate big enough that its noise is smaller than the effect you care about. For a gain of a few points that means hundreds of problems, not dozens. In this pilot the training itself did nothing measurable, so the gate had nothing real to find.

## Limits

- Small models, GSM8K only, one prompt, greedy decoding. Qwen's looping is bolted on, not trained in.
- RSI-S is a single seed per arm, 4 generations, and a gate set the model already does well on (84.4% against 76.7% on the sealed set), which leaves the gate little room to show a gain. It could not detect a gain under about 5 points. It says the recipe showed no effect here, not that it cannot work.
- The reward uses the gold label, a stronger verifier than a model checking itself; I did not test self-generated checks.
- A closed-form, no-backprop edit of the same control tensors was tried on the Qwen retrofit first and did not work: it did not repair two passes (0 to 3%) and damaged one pass. I did not tune it or run it on Ouro, which shows no collapse for it to repair. That is a failure of this retrofit, not a verdict on the method.
- The gate pool is GSM8K training problems; Ouro may have seen them, which could inflate its gate-set score.
- Ouro runs only with in-process patches on transformers 4.54.1 (cache properties, mask sizes) and batch size 16.

## Reproduce

`scripts/rsi.py` (library), `noise.py` then `analyse_noise.py` (RSI-G), `depth_qwen.py` and `depth_ouro.py` (RSI-D), `rsi_s.py gate|nogate results/rsis.jsonl 1 4` (RSI-S), `analyse_final.py`, `diagrams.py`. Run with `python3 -I`. Data splits are fixed by seed 1. Pinned: transformers 5.22.1 (Qwen) and 4.54.1 (Ouro), torch 2.12 ROCm.
