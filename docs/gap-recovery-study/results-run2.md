# Gap recovery study, run 2 (edge dedupe fix), 2026-12-10

Image `subarr-subgen:dev-2026.12.4-cde05ff` (port-19 with the `_merge_words` edge dedupe, DeepSeek
run 1f23bcf4), `GAP_RECOVERY=1`, default `GAP_*`. Only the 12 clips where run 1 recovered
something (work dir `~/study-gaprec-r2`), compared byte for byte with run 1's gaprec output.

- C7: the `A A moment of weakness` duplicate is gone. Run 1's Companion `Okay, Okay, continue` was
  a second edge duplicate.
- Same: C3, C6, C8, Emily the Criminal, Brimstone, Steppenwolf. C1 moved 40 ms.
- NOT REPEATABLE: C7's recovered line changed (`Wolnycki` -> `Wolicki`, timing), American Murderer,
  Army of Thieves and B.R.I. recovered different lines (B.R.I. lost `Contact on the left!`, gained
  `To the right, back up to your right! I'm moving!`), Companion recovered 0 (run 1: 2).
- Cause (reasoned, not yet measured): the recovery listens inherit the live temperature fallback
  `[0.0, 0.2 ... 1.0]`; with VAD off on noise the greedy decode often fails a threshold and the
  retry samples at random. The first pass rarely falls back, which is why every no-gap clip was
  byte-identical across arms.
- Controls: still no cue inside any stretch, but one clean run proves little when the output is
  random.

## Decision (Judd, 2026-12-10)

Recovery listens use `temperature=0.0` (one greedy attempt, no sampled retry); the first pass keeps
the live kwargs. This amends the spec's "all other first-pass kwargs unchanged". Next: build it,
then a FULL rerun of both batches done TWICE, which must be byte-identical to each other, before the
control verdict is re-read.
