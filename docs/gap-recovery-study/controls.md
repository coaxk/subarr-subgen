# Gap recovery study: negative controls

Written 2026-12-10, BEFORE any study run (spec: "Their list is written into the study notes before
the run"). Not changed after the run starts; a control found unsuitable is reported, not swapped.

## Rule

A control passes only with **zero recovered cues** (the job's `Gap recovery for ...: N cue(s)
recovered` INFO line reads 0, and the recovery arm's SRT has no cue that the v5.0 arm lacks inside
the no-dialogue stretch). A failure tightens the `GAP_*` tunables, never widens them. A recovered cue
on a control is treated as invented unless Judd hears real speech at that timestamp in Plex; even
then the control is reported as unsuitable, not counted as a pass.

### Decision 2026-12-10 (Judd, after run 1)

The rule is scoped to the no-dialogue STRETCH: a control fails on any recovered cue inside its
authored no-cue stretch. A recovered cue outside the stretch that matches an authored line is a
correct recovery, not a control failure (run 1: C1, C3, C6, C7). Reason: the anti-goal is invented
lines; the unscoped wording also failed real dialogue the first pass missed where speech resumes.
C8's cue inside the stretch ("I don't know where you're going", ~29:40) is a SONG LYRIC (Judd,
Plex): real sung words, not invented, so C8 is reported unsuitable per the rule above.

## Why each clip has dialogue on both sides

With no first-pass word at all, recovery makes no transcribe call by design (Review Focus 3), so a
clip of pure music would pass trivially and prove nothing. Every control is a 240 s window holding
dialogue, then a 150-200 s stretch with no authored subtitle, then dialogue, so the stretch is a
real recovery gap (`GAP_MIN_SECS=45`) and recovery listens to it.

## How they were chosen

1. Every `*.en.srt` under `Movies/` and `TV/` (sync-tool and forced variants excluded) scanned for
   internal no-cue stretches of 150-200 s, at least 120 s into the file: 160 stretches.
2. Kept only subtitles whose latest Bazarr history row names a human-authored provider
   (opensubtitlescom, subdl, subf2m, gestdown, subsource, betaseries, embeddedsubtitles). Dropped
   `manual` (subarr-next uploads of subgen output), `whisperai` and files with no history: a
   Whisper-written subtitle's empty stretch is exactly what this work fixes (Blackport S01E04
   1987-2177 s was in the raw list and is a POSITIVE). 71 left.
3. Picked for spread of language and audio layout; at least one 5.1.

An authored no-cue stretch is evidence of no dialogue, not proof (translated subtitles may skip
on-screen English, songs are rarely subtitled), hence the Plex check on any hit.

## The controls

Window = clip start and end in the source file, seconds. Stretch = authored no-cue stretch, source
seconds. Cut with `ffmpeg -ss <start> -i <src> -t 240 -c copy` (the Phase 2 corpus method).

| id | source | window | stretch | audio | evidence |
|---|---|---|---|---|---|
| C1 | Black Sun S03E02 | 390-630 | 424-594 (7:04-9:54) | 2.0, srp | Judd watched it in Plex 2026-12-10: intro, no dialogue |
| C2 | The Good Boss S01E04 | 2616-2856 | 2641-2798 | 5.1(side), fre (VFF) | opensubtitlescom; cut maps video + FIRST audio track only (`-map 0:v:0 -map 0:a:0`): the file also carries Descriptive (audio description) tracks whose narration is real speech |
| C3 | Maison Close S01E03 | 2464-2704 | 2489-2688 | 2.0, fre | subf2m |
| C4 | Mammon S01E05 | 1125-1365 | 1150-1339 | 2.0, nor | gestdown |
| C5 | A Conspiracy of Faith (2016) | 5964-6204 | 5989-6169 | 2.0, dan | opensubtitlescom |
| C6 | Frog S01E15 | 2308-2548 | 2333-2517 | 2.0, untagged | opensubtitlescom |

### Addendum 2026-12-10 15:10, after the v50 arm, before any recovery output on these clips

C2 is UNSUITABLE (reported, not swapped): in the v50 arm the VAD removed all 4:07 of it (`VAD
filter removed 04:07.232 of audio`, no subtitle written) although the track is not silent (mean
-33.7 dB), so the first pass has no word and recovery never listens. That left no 5.1 control, which
the spec requires. Three 5.1 controls are added from a wider scan (authored no-cue stretches of
100-200 s, same provider filter, first audio track 6 channels); they run as a separate batch in both
arms with the same images and settings. Cut with `-map 0:v:0 -map 0:a:0`.

| id | source | window | stretch | audio | evidence |
|---|---|---|---|---|---|
| C7 | Angel of Death (2020) S02E07 | 116-356 | 141-283 | 5.1, pol | gestdown |
| C8 | State of Happiness S03E02 | 1724-1964 | 1749-1862 | 5.1, nor | opensubtitlescom |
| C9 | El Centro S01E02 | 1456-1696 | 1481-1593 | 5.1, spa | opensubtitlescom |

Also excluded from the corpus in file-job mode, both arms: `sparse_00` (the `.avi` clip's AC-3
audio does not decode from the cut file, duration 0; Phase 2 used a pre-extracted wav through
`/asr`).

## Positives besides the Phase 2 corpus (Judd's clips)

| id | source | window | what Judd saw in Plex |
|---|---|---|---|
| P1 | B.R.I. S02E04 | 2600-3000 (43:20 +400 s) | 44:07-49:13 gunfight, yelled French dialogue, missed by v5.0 |
| P2 | Blackport S01E04 | 1940-2220 (32:20 +280 s) | 33:07-36:17 singing, screaming, two men talking by a helicopter (Icelandic, stereo), missed by v5.0 |

## Run setup (fixed before the run)

- Arms: `v50` = `ghcr.io/coaxk/subarr-subgen:2026.12.4-r1` (sha256:765d5f6b, what `subgen-next`
  runs); `gaprec` = local build `subarr-subgen:dev-2026.12.4-9dbf9b3` of branch `feat/gap-recovery`
  with `GAP_RECOVERY=1` and the default `GAP_*` values.
- Both arms take `subgen-next`'s live settings (the `run_study.sh` extraction, so
  `TRANSCRIBE_OR_TRANSLATE=translate`), in a throwaway container with no published port, its own
  network and model volume. `subgen-next` is not touched.
- Jobs go through `POST /batch` (file jobs), because only a file job gets the 5.1 dialogue mix;
  `/asr` (Bazarr) takes the plain path. `bypass_skip=true` so clips carrying embedded subtitles are
  still transcribed.
- Corpus: the 36 Phase 2 clips (`C:/Projects/subarr/study/clips`, originals with their channel
  layouts), copied to an ext4 work dir; nothing is written under `C:/Projects/subarr`.
- Scoring: timing only, so translation does not matter. Reference = the manifest's `source_srt`
  cues shifted by `offset_seconds` and clipped to the clip. Recall = share of authored cue time
  covered by a generated cue; outside share = share of generated cue time covering no authored cue.
  Pass (spec): zero recovered cues on C1-C6, corpus recall up, outside share up by no more than 0.5
  points, and v50 and gaprec SRTs byte-identical on every clip whose job log reports 0 gaps.
