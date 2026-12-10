# Gap recovery study, run 3 (temperature 0), 2026-12-10

Image `subarr-subgen:dev-2026.12.4-975d5d9` (port-19 with recovery listens at `temperature=0.0`,
DeepSeek run cb48f4e4, image id `sha256:28b4acae`), `GAP_RECOVERY=1`, default `GAP_*`. Full set:
the 36 corpus clips, C1-C9 and P1-P2 (47 files, one batch), run TWICE in separate work dirs
(`~/study-gaprec-t0a`, `~/study-gaprec-t0b`, media hard-linked from the run 1 dirs). Scored against
run 1's v50 output (both v50 batches merged by symlink under each `out/v50`).

## Repeatability

- `diff -rq` of the two runs' output: IDENTICAL, 44 of 44 SRTs.
- The 21 `Gap recovery for ...` log lines are identical between the runs.
- So run 2's non-repeatability was the temperature fallback sampling, now measured, not reasoned.

## Score (identical for both runs)

- Corpus recall 0.6711 -> 0.6719 (run 1: 0.6718). Outside share 36.75% -> 36.86% (+0.11 points,
  limit 0.5; run 1: 36.84%).
- Recovery failures logged: 0. No-gap clips not byte-identical to v50: none.
- Changed from run 1: Midnight Special now recovers 1 cue (run 1: 0); Companion recovers 0 (run 1:
  2, one of them the `Okay, Okay` edge duplicate); American Murderer recall 0.452 -> 0.456.
- NOREF (reference srt gone from the library) and `sparse_00` (AC-3 cut, no audio) as before.

## Controls (stretch rule, clip-relative seconds)

| id | stretch in clip | recovered cue not in v50 | verdict |
|---|---|---|---|
| C1 | 34-204 | 205.4 `What are you doing?` | pass, outside the stretch |
| C2 | - | VAD removed all, no output | unsuitable (addendum) |
| C3 | 25-224 | 237.0 `Here, wipe your tears.` | pass, outside |
| C4 | 25-214 | none | pass |
| C5 | 25-205 | none | pass |
| C6 | 25-209 | 214.7 `Where you go alone?` | pass, outside |
| C7 | 25-167 | 197.3 `I want you to kill Piotr Wolnycksi.` | pass, outside |
| C8 | 25-138 | 58.0 `I don't know where you're going` | unsuitable, song lyric (Judd) |
| C9 | - | VAD removed all, no output | unsuitable (addendum) |

Positives: P1 (B.R.I.) recovers 3 cues in the gunfight, `Contact on the left !`, `I'm moving!` and
`Go, go, go!`; P2 (Blackport) recovers 0, as in run 1.

## Verdict against the spec gates

All four pass: no recovered cue inside any suitable control stretch, corpus recall up, outside share
up 0.11 points, no-gap clips byte-identical to v50. And the output is now repeatable.
