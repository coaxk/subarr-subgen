# Gap recovery: dialogue that speech detection threw away

Status: DESIGN APPROVED by Judd 2026-12-10 (approach B and all Edmund calls). Nothing built yet. Builder check done; its nine
questions are answered inline and marked "Edmund's call".

## Why

On v5.0 (`2026.12.4-r1`), two long stretches of real dialogue came out with no subtitles at all
(Judd checked both in Plex, 2026-12-10):

- **B.R.I. S02E04** 44:07-49:13: a gunfight, French, yelled lines over gunfire. 5.1 E-AC-3 track
  (the file has two audio tracks, so subgen extracts it with ffmpeg `ac=1`).
- **Blackport S01E04** 33:07-36:17: singing, screaming, two men talking beside a running helicopter.
  Icelandic, stereo, one audio track (so faster-whisper decodes the file itself).

A third gap, **Black Sun S03E02** 7:04-9:54, is a real no-dialogue intro and must STAY empty.

Diagnosis (clips run inside `subgen-next` with the live `SUBGEN_KWARGS`, task translate; script and
raw output in the 2026-12-10 session scratchpad `vadgap.py` / `vadgap-out.txt`):

| | B.R.I. gap (306 s) | Blackport gap (190 s) |
|---|---|---|
| Silero speech found, threshold 0.35 (live) | 0.0 s | 3.1 s |
| same, 0.2 / 0.1 | 0.1 s / 3.8 s | 4.1 s / 8.1 s |
| same, centre channel only, 0.35 / 0.2 / 0.1 | 8.1 / 15.4 / 25.5 s | n/a (stereo) |
| translate, VAD 0.2 | nothing new | nothing new |
| translate, VAD off | real lines recovered ("Contact on the left!", "Get the car!", "I'll cover you", "Go, go, go!") plus an invented chain 45:20-45:44 ("You're going to die… I'm dead… I'm alive") | the helicopter conversation recovered ("Are you not tired of the weather?…") plus an invented chain 34:43-35:11 ("I'm bad… I'm good… I'm clever") |
| translate, centre channel only, live kwargs | clean lines 44:00-44:20, then nothing | n/a |

So the speech detector (Silero, `vad_filter`), not Whisper, discards speech under loud effects, and
lowering its threshold does not fix it. Whisper hears the speech once the detector is out of the way,
but then also invents text. The 2026-09-13 corpus study already found 0.30 bought nothing over 0.35.

## Goals

1. Recover dialogue in long stretches the first pass left empty, on the faster-whisper backend.
2. For tracks with 5 or more channels, feed recovery a mix that favours the dialogue channel.
3. Leave the first pass and every non-gap cue unchanged.

## Anti-goal (Judd, 2026-12-10)

**An invented line in a gap is worse than a missed one.** Every threshold in this design is set to
keep false cues at zero on the negative controls, even at the cost of recall. A version that recovers
more dialogue but puts one invented line into the Black Sun intro or a music-only stretch FAILS.

## Non-goals

- The whisper.cpp backend (not live here; its own speech check already exists).
- Changing the Silero threshold or any first-pass kwarg.
- Voice/effects separation models (Demucs and similar): they would bring torch back into an image
  v5.0 made torch-free.
- A subarr UI control. An env switch is enough for now.

## Approaches considered

- **A. Confidence gates only** on a single VAD-off re-transcription of each gap: word confidence,
  Whisper's no-speech score, a filter for runs of short templated lines. Cheapest. Rejected as the
  core because the measured invented chain scored like real lines (`avg_logprob` -0.96 for "I'm going
  to kill you", -1.17 for "Get the car!"), so the gates alone would have to cut real lines hard.
- **B. Two shifted listens must agree, then the same gates.** CHOSEN (Judd, 2026-12-10). Real speech
  survives a shift of Whisper's 30 s window; invented text depends on the window and tends to change.
  Costs a second decode, but only over gap audio.
- **C. Source separation**: rejected, see Non-goals.

## Design

### Where it runs

After the first pass of a faster-whisper job, before `split_segments`. Both callers:
`gen_subtitles` (file jobs, `/batch`, folder scans) and the `/asr` handler (Bazarr). It works on the
flat word list that `extract_words` returns, inserting recovered words in time order; everything
downstream (repeat collapse, credit filter, cue building) then runs as today over the merged list.

Recovery reads its gate inputs from ITS OWN faster-whisper segments (`avg_logprob`,
`no_speech_prob`, `compression_ratio`, `words[].probability`); `extract_words` and the first pass
are not changed, so first-pass output stays byte-identical. Recovered segments are flattened with
the same `extract_words` before merging. (Builder-check answer, Edmund's call.)

Timeline: gaps are found and recovered words placed in the first-pass timeline, BEFORE the `/asr`
`audio_offset` shift, which then applies once to the merged list as today. Recovered words are
shifted by their slice's start; any recovered word whose midpoint falls outside the gap itself (in
the 2 s padding) is dropped, so a recovered word can never overlap a first-pass word and the merge is
a plain time-ordered insert. (Edmund's call.)

Cancellation: a job a worker has taken cannot be cancelled in this stack (`/queue/cancel` answers
"already processing"), so recovery adds no cancel check; its time counts toward the job like the
first pass. (Amended during planning: the original call assumed a running-job cancel that does not
exist.)

### Switch

`GAP_RECOVERY` env, **default off in the image** (upstream behaviour unchanged unless asked).
`subgen-next` turns it on only after the measurement below passes. The `vanilla` kwargs base
(`[PATCH 0017]`, used by the arena) never runs recovery.

### Finding gaps

A gap is a stretch with no first-pass word of at least `GAP_MIN_SECS` (proposed 45 s, to be measured),
including the stretch before the first word and after the last. Gaps are taken from first-pass WORD
timestamps, not cues.

### The audio for recovery

- Tracks with **5 or more channels**: a dialogue-weighted mono mix via ffmpeg `pan`, centre at full
  weight plus a fraction of front left/right, LFE and surrounds excluded. Starting weights
  `FC + 0.3*FL + 0.3*FR`; the measurement picks the final fraction.
- Fewer channels: the same plain mono downmix the first pass used.
- `/asr` receives audio Bazarr already decoded (usually mono), so it gets the plain path; recovery
  still runs there, only the mix does not.
- AMENDED during planning (timeline safety): with `GAP_RECOVERY` on, the first pass receives the
  audio as a 16 kHz float array decoded with faster-whisper's own `decode_audio` (exactly what
  `model.transcribe` does internally with a path or BytesIO, so first-pass output is unchanged), and
  recovery SLICES that array per gap (padded 2 s each side). Recovered timing is therefore in the
  first pass's timeline by construction. A 5+ channel track gets ONE extra full-track ffmpeg decode
  with the dialogue pan, mirroring the first pass's track lead handling; if its length differs from
  the plain array by more than 1 s, recovery uses the plain array and logs why. Whisper runs only on
  gap slices.
- File jobs decode the SAME track the first pass used (`-map 0:<index>`; a single-track file uses its
  only audio stream), so the track choice in `handle_multiple_audio_tracks` must be exposed to
  recovery (how is the builder's). The channel count comes from the existing `get_audio_tracks`
  probe (`channels`). The pan names channels (`FC`, `FL`, `FR`); if ffmpeg rejects it because the
  layout has no `FC`, recovery falls back to the plain downmix and logs it once. (Edmund's call.)
- `/asr` decodes its input (raw PCM, encoded bytes or `audio_path`) once to a 16 kHz mono float array
  and slices that in memory; no temp files. (Edmund's call.)

### Recovery pass

Each gap is transcribed twice with `vad_filter: false`, the first pass's language and task FORCED (no
language re-detection on noise), all other first-pass kwargs unchanged:

- listen 1 starts at the gap start (minus padding);
- listen 2 starts 15 s later (half of Whisper's 30 s window), so the two listens' windows never line
  up; the first 15 s of the gap are covered by listen 1 only and so cannot pass agreement (accepted:
  missed over invented).

### Keeping a line (all must hold)

1. **Agreement**: a listen-1 segment is kept only if a listen-2 segment overlaps it in time (with a
   tolerance, proposed 1.5 s) and their normalised texts match closely (proposed token similarity
   >= 0.8). Kept text and timing come from listen 1.
2. **Gates** on the kept segment: mean of `word.probability` over the segment's words above a floor
   (starting value 0.6, from the whisper.cpp speech check's `_NOSPEECH_MAX_P`); Whisper `no_speech_prob`
   below a ceiling (starting value 0.6, the live `no_speech_threshold`); compression ratio below
   `compression_ratio_threshold` as resolved in the job's own kwargs; not a
   credit pattern (`_is_credit`); not a suspect phrase (`_is_suspect`).
3. **Run filter**: inside one gap, a run of 4 or more consecutive kept segments of 6 words or fewer
   that share their first normalised word ("I'm bad / I'm good / I'm clever") is dropped whole.
   (Amended during planning: the opening PAIR differs in that very example.)

All numeric values above are starting points; the measurement sets them, and the rule for setting
them is the anti-goal: the strictest values that keep the negative controls at zero.

### Reporting

- One INFO line per job when recovery ran: gaps examined, cues recovered, segments dropped by
  agreement / gates / run filter.
- No per-cue marking: a cue can merge recovered and first-pass words, and the faster-whisper path
  builds no quality report today. The INFO line is the record. (Edmund's call.)
- The progress log lines subarr parses (`ProgressHandler` format, `_consume_segments_with_progress`)
  must not change shape. Recovery logs its own lines and never emits a progress line that could read
  as the job restarting or going backwards. ⚠️ subarr parses that regex: check the subarr contract
  list in `docs/port-2026.12.2-plan.md` before adding any line that starts like a progress line.

## Measurement before release (the gate)

Run in a throwaway study container exactly like `docs/phase5-study/run_study.sh` (no published port,
own network and model volume, `subgen-next` untouched), arms: v5.0 as-is vs v5.0 + recovery.

- **Positive set**: the 36-clip Phase 2 corpus (`C:/Projects/subarr/study/clips`, originals with
  their channel layouts; scorer from Phase 2) plus the two Judd clips (B.R.I. 43:20 +400 s,
  Blackport 32:20 +280 s).
- **Negative controls**: Black Sun S03E02 6:30-10:30 (intro, no dialogue) plus at least three
  music-only or effects-only stretches with no authored subtitle, chosen from the library, at least
  one of them 5.1. Their list is written into the study notes before the run.
- **Pass**: zero recovered cues on every negative control; recall against authored subtitles up on
  the corpus; the share of captioning outside authored subtitles not up by more than 0.5 percentage
  points; first-pass output byte-identical to v5.0 for any clip with no gap.
- The thresholds and mix weight are tuned on the corpus and the Judd clips, then confirmed on the
  negative controls; a failure on a negative control tightens, never widens.

## Constraints

- Lands as a new patch at the end of `patches/series`, built and released only AFTER `2026.12.4-r1`
  is promoted to stable (soak ends 2026-12-16). Not stacked onto the soaking release.
- No new Python dependency; ffmpeg and faster-whisper only.
- Bounded cost: recovery time is roughly 2x the total gap duration at the first-pass decode rate,
  and recovery never runs on a job whose first pass produced no words at all (that is a music file or
  a wrong track, and the quality report already flags it).
- Tests: unit tests for gap finding, agreement matching, the run filter and the pan string, using
  synthetic word lists; no GPU needed for them.

## Order of work

1. The patch with its unit tests, `GAP_RECOVERY` default off (safe to build before 12-16).
2. The study: Edmund picks and writes down the negative controls, then runs the arms with the Phase 2
   runner and scorer (`C:/Projects/subarr/scripts/phase2_run_arm.py` and the Phase 2 scoring).
3. Thresholds and mix weight set from the study, then release after the stable promotion, then
   `GAP_RECOVERY=1` on `subgen-next`.

## Left to the builder

- Function names and where in the patch the helpers sit.
- The text normalisation used for agreement (reuse `_norm_word` if it fits).
- How the per-gap ffmpeg decode is shared between `gen_subtitles` and `/asr`.
