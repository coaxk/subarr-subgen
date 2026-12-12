# Gap recovery study, run 1 (default tunables), 2026-12-10

Arms: `v50` = `ghcr.io/coaxk/subarr-subgen:2026.12.4-r1`; `gaprec` = `subarr-subgen:dev-2026.12.4-9dbf9b3`
(image sha256:8763e5a7) with `GAP_RECOVERY=1`, every `GAP_*` at its default. File jobs via
`/batch`, `subgen-next` live settings (translate). Work dirs `~/study-gaprec` and
`~/study-gaprec-add` in WSL; full scorer output `out/score-default.txt`.

## Corpus (35 clips; sparse_00 excluded, its cut .avi has undecodable AC-3)

- Recall vs authored: 0.6711 -> 0.6718. Outside share: 36.75% -> 36.84% (+0.09 pt, limit 0.5).
- 10 clips had a gap (>= 45 s); 6 of them changed (13 recovered cues). Every clip with no gap,
  and every gap clip with 0 recovered, is byte-identical to v50. Recovery failures logged: 0.
- 8 of the 36 Phase 2 reference subtitles (`*.alass.srt`) no longer exist in the library; those
  clips are counted in neither recall nor outside share (NOREF in the scorer output).
- Every recovered corpus cue that has a reference sits on an authored line (American Murderer's
  four match its Hebrew subtitle line by line; Companion's matches word for word; Brimstone's is
  a mishearing of a real line). Steppenwolf "Hello." and Army of Thieves (2 cues) have no reference.
- The gain is small because 4-minute clips rarely hold a 45 s gap; the corpus measures safety more
  than recall.

## Judd's clips

- P1 B.R.I. S02E04: 3 recovered, all real (Contact on the left!, Go, go, go!, Come on, come on!).
- P2 Blackport S01E04: 0 recovered (18 dropped by agreement). The stereo helicopter scene is NOT
  recovered at default values.

## Negative controls

| id | recovered | where | verdict |
|---|---|---|---|
| C1 Black Sun | 1 | 595.3 "What are you doing?" | authored 594.7 "...are you doing?": real, at the end of the stretch |
| C2 Good Boss | n/a | VAD removed all 4:07 | unsuitable (no first-pass word) |
| C3 Maison Close | 1 | "Here, wipe your tears." | authored 2688.1 "Here. Dry your tears.": real, end of stretch |
| C4 Mammon | 0 | | pass |
| C5 Conspiracy of Faith | 0 | | pass |
| C6 Frog | 1 | "Where you go alone?" | authored 2520.3 "Where did you go alone?": real, end of stretch |
| C7 Angel of Death (5.1) | 3 (1 new cue) | "I want you to kill Piotr Wolnycki." | authored 309.8 "I need you to kill Piotr Wolnicki.": real, after the stretch |
| C8 State of Happiness (5.1) | 2 (1 new cue) | clip 58.0 "I don't know where you're going" | INSIDE the authored no-cue stretch (source ~1782 s, ~29:40). Unverified: needs a Plex listen |
| C9 El Centro (5.1) | n/a | no subtitle in either arm | unsuitable (no first-pass output) |

Cue times in a control clip can sit a few seconds off the source because `-c copy` cuts at a
keyframe; the authored line match is by text.

**Against the pre-registered rule ("zero recovered cues on every control") run 1 FAILS**: C1, C3,
C6, C7 and C8 each recovered something. Four of the five are real authored dialogue just outside
the no-dialogue stretch (the first pass missed the first line after it, so the gap ran past the
stretch). C8 is the only cue inside a no-dialogue stretch.

## Defect found

C7: `A A moment of weakness. Fuck!` - a recovered word at the gap edge duplicates the first-pass
word it overlaps (v50 `A moment of weakness`). `_merge_words` does not drop a recovered word that
overlaps a first-pass word at the gap boundary.

## Open for Judd

1. Is a real authored line recovered at the edge of a control a failure? The pre-registered rule
   says yes; its intent (the anti-goal) is invented lines.
2. C8 at State of Happiness S03E02 ~29:38-29:45: speech, a song lyric, or nothing?

## Verdict after Judd's decisions (2026-12-10)

Rule scoped to the stretch (controls.md, Decision): C1, C3, C4, C5, C6, C7 have zero cues inside
their stretch; C8's cue is a song lyric (unsuitable control); C2, C9 unsuitable. Six valid controls,
one of them 5.1 (C7). With recall up, outside share +0.09 pt and no-gap clips byte-identical, the
DEFAULT tunables pass. Outstanding before release: the gap-edge duplicate-word defect (C7).
