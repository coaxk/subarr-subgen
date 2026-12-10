# Gap Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Recover dialogue that Silero VAD discarded in long stretches of a faster-whisper job, keeping only lines two shifted VAD-off listens agree on and that pass confidence gates.

**Architecture:** One new patch, `patches/port-19-gap-recovery.patch`, appended to `patches/series`. It adds pure helpers plus one orchestrator to `subgen.py`, wires them into `gen_subtitles` and `asr_task_worker` behind `GAP_RECOVERY` (default off), and carries its tests at `tests/subarr_port/test_gap_recovery.py` inside the patched tree (the PR workflow's "patched tree test suite" step runs them with the ML packages stubbed by `upstream/tests/conftest.py`).

**Tech Stack:** Python 3.10, faster-whisper 1.2.1, ffmpeg-python, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-gap-recovery-design.md` (approved 2026-12-10, three planning amendments marked in it).

## Global Constraints

- `GAP_RECOVERY` default OFF. With it off, `gen_subtitles` and `asr_task_worker` pass `model.transcribe` exactly the object they pass today (path, BytesIO or array) and run no new code.
- Missed over invented: every tie or doubt drops the line.
- faster-whisper backend only; `transcribe_backend == 'whispercpp'` and the `vanilla` kwargs base never run recovery.
- No new dependency. `difflib` (stdlib) for text similarity; `faster_whisper.decode_audio` imported INSIDE the function that uses it (the test conftest stubs ML modules).
- Recovery's own `model.transcribe` calls are drained with `list(...)`, NEVER through `_consume_segments_with_progress` (subarr parses those progress lines).
- Tunables read once at import, env name = constant name, defaults: `GAP_MIN_SECS=45`, `GAP_PAD_SECS=2`, `GAP_SHIFT_SECS=15`, `GAP_MATCH_TOL_SECS=1.5`, `GAP_MATCH_MIN_SIM=0.8`, `GAP_MIN_WORD_P=0.6`, `GAP_MAX_NO_SPEECH=0.6`, `GAP_RUN_MIN=4`, `GAP_RUN_MAX_WORDS=6`, `GAP_MIX_SIDE_WEIGHT=0.3`. (Env-tunable so the study tunes them without a rebuild.)
- Windows edits to `upstream/subgen.py`: `newline=""` on read and write; check with `git -C upstream diff --numstat` (docs/developing-a-patch.md step 4).
- Never kill processes by image name; stop only a PID you started.

## Review Focus

1. A 5+ channel track whose layout has no `FC` (ffmpeg rejects the pan): recovery must fall back to the plain array, not fail the job. Test in Task 2 (`test_recovery_audio_falls_back_when_mix_fails`).
2. A gap at the very start or end shorter than `GAP_SHIFT_SECS + 1`: listen 2 has under 1 s of audio, so the gap is skipped, never transcribed with an empty slice. Test in Task 1 (`test_recover_skips_gap_too_short_for_second_listen`).
3. A first pass with NO words (music file, wrong track): zero recovery transcribe calls. Test in Task 1 (`test_find_gaps_no_words_is_empty`) and Task 2 (`test_no_first_pass_words_no_recovery_calls`).
4. `/asr` with an `audio_offset`: recovered words are merged BEFORE `apply_timestamp_offset`, so they shift with everything else. Test in Task 2 (`test_asr_recovery_runs_before_offset`).
5. A multi-track file where the language pick is not track 0: the mixed decode maps the same stream index the first pass used. Test in Task 2 (`test_pick_audio_track_shared_by_both_paths`).

---

### Task 0 (main session): baseline tree

- [ ] In worktree `C:\Projects\subarr-subgen-gaprec` (branch `design/gap-recovery`, renamed `feat/gap-recovery` when code lands): `git submodule update --init upstream`, `bash scripts/apply-patches.sh`, then the TEMP baseline commit inside `upstream` (docs/developing-a-patch.md step 3).
- [ ] Confirm the suite is green before any change: `cd upstream && python -m pytest -q -p no:cacheprovider --timeout=60 tests/subarr_port` in the dspilot subgen task image. Record the pass count.
- [ ] Decide the builder route: DeepSeek `dspilot` per the standing rule if it can take the applied submodule tree as its repo; otherwise the sonnet `builder`. Announce the hand-off.

### Task 1: pure helpers and the recovery orchestrator

**Files:**
- Modify: `upstream/subgen.py` (new block after `_drop_unsupported_cues`, which sits beside the hallucination helpers it reuses)
- Test: `upstream/tests/subarr_port/test_gap_recovery.py`

**Interfaces:**
- Consumes (existing): `_norm_word(word) -> str`, `_is_credit(text) -> bool`, `_is_suspect(text) -> bool`, `extract_words(fw_segments) -> list[dict]` (dicts with `word`, `start`, `end`).
- Produces:
  - `GAP_RECOVERY: bool` and the ten tunables above.
  - `_find_gaps(words: list, duration: float, min_secs: float) -> list[tuple[float, float]]`
  - `_dialogue_pan(channels: int, side_weight: float) -> str | None`
  - `_seg_mean_p(seg) -> float`
  - `_segments_agree(a, b, tol: float, min_sim: float) -> bool`
  - `_passes_gates(seg, min_p: float, max_no_speech: float, max_cr: float) -> bool`
  - `_drop_templated_runs(segs: list, run_min: int, max_words: int) -> list`
  - `_recover_gaps(model, audio, gaps: list, fw_call: dict, language: str, sr: int = 16000) -> tuple[list, dict]` returning (recovered word dicts in the first-pass timeline, stats dict with keys `gaps`, `recovered`, `dropped_agreement`, `dropped_gates`, `dropped_runs`, `skipped_short`)
  - `_merge_words(first: list, recovered: list) -> list`

`seg` everywhere is a faster-whisper `Segment`-like object: `.start`, `.end`, `.text`, `.avg_logprob`, `.no_speech_prob`, `.compression_ratio`, `.words` (each `.word`, `.start`, `.end`, `.probability`). Tests use `types.SimpleNamespace`.

- [ ] **Step 1: Write the failing tests** (all in `test_gap_recovery.py`; `W(t0, t1, text="x")` builds a word dict, `S(start, end, text, p=0.9, ns=0.1, cr=1.5)` builds a segment whose words split `text` evenly across the span with probability `p`):
  - `test_find_gaps_no_words_is_empty`: `_find_gaps([], 600, 45) == []`
  - `test_find_gaps_interior_leading_trailing`: words at 50-51 and 200-201, duration 300 → `[(0, 50), (51, 200), (201, 300)]`
  - `test_find_gaps_threshold_inclusive`: a 45.0 s gap is included, 44.9 s is not
  - `test_find_gaps_last_word_past_duration`: last word ends at 301, duration 300 → no trailing gap, no negative span
  - `test_dialogue_pan`: `_dialogue_pan(6, 0.3) == "pan=mono|c0=FC+0.3*FL+0.3*FR"`; `(8, 0.3)` same string; `(5, 0.3)` same; `(2, 0.3) is None`; `(0, 0.3) is None`
  - `test_seg_mean_p`: words p 0.5 and 0.7 → 0.6; no words → 0.0
  - `test_agree_same_text_overlapping`: `S(10,12,"Get the car!")` vs `S(10.4,12.3,"get the car")` → True
  - `test_agree_rejects_far_apart`: same text, starts 5 s apart → False
  - `test_agree_rejects_different_text`: "Get the car!" vs "I'm going to kill you" overlapping → False
  - `test_agree_rejects_empty_text`: "" vs "" → False
  - `test_gates_each_failure`: passes with defaults; fails with p=0.5; fails with ns=0.7; fails with cr=2.5 (max 2.4); fails for text "Thanks for watching"; fails for a segment with no words
  - `test_templated_run_dropped`: "I'm bad." "I'm good." "I'm clever." "I'm smart." consecutive → all four dropped
  - `test_templated_run_of_three_kept`: three such → kept
  - `test_templated_run_broken_by_long_line`: a 7-word line in the middle breaks the run → none dropped
  - `test_recover_keeps_only_agreed_lines`: fake model, call 1 (listen 1) returns A "Contact on the left" and B "You're going to die here", call 2 returns A' (same text, same absolute time once shifted) only → recovered words spell A only; `stats["dropped_agreement"] == 1`
  - `test_recover_shifts_into_first_pass_timeline`: gap (100, 160), pad 2: listen 1 slice starts at 98 s, listen 2 at 113 s; a segment the fake returns at slice-relative 5.0 s from listen 1 lands at 103.0
  - `test_recover_drops_words_in_padding`: an agreed segment whose words straddle the gap start keeps only words whose midpoint is inside the gap
  - `test_recover_forces_vad_off_and_language`: both fake calls received `vad_filter=False`, `language="fr"`, and the job's `task`; every other `fw_call` key passed through unchanged
  - `test_recover_skips_gap_too_short_for_second_listen`: gap (0, 15.5) with shift 15 → zero model calls, `stats["skipped_short"] == 1`
  - `test_merge_words_time_order`: interleaves by `start`, stable for equal starts

- [ ] **Step 2: Run and see them fail**
  Run: `cd upstream && python -m pytest -q -p no:cacheprovider --timeout=60 tests/subarr_port/test_gap_recovery.py`
  Expected: FAIL (`AttributeError: module 'subgen' has no attribute '_find_gaps'` or similar)

- [ ] **Step 3: Implement the Produces list in `upstream/subgen.py`.** Notes the tests do not fix:
  - `_segments_agree`: overlap test is `a.start <= b.end + tol and b.start <= a.end + tol`; similarity is `difflib.SequenceMatcher(None, ta, tb).ratio()` over `_norm_word` token lists with empties removed.
  - `_recover_gaps` per gap: listen-1 slice `[max(0, gs - pad), min(dur, ge + pad)]`, listen-2 slice starts `shift` later, skip when listen 2 has under 1 s. Each call is `model.transcribe(slice, **{**fw_call, "vad_filter": False, "language": language})`, drained with `list(segments)`. Shift segment and word times by the slice start. Keep a listen-1 segment that agrees with ANY listen-2 segment, then gates (`max_cr` = `fw_call.get("compression_ratio_threshold", 2.4)`), then `_drop_templated_runs` over the kept list for that gap, then `extract_words` and the gap-midpoint filter.

- [ ] **Step 4: Run the file; then the whole port suite**
  Run: the Step 2 command, then `python -m pytest -q -p no:cacheprovider --timeout=60`
  Expected: new file all PASS; the suite's previous pass count plus the new tests, 0 failures.

- [ ] **Step 5: Commit inside `upstream`** (`1900: gap recovery helpers`), per docs/developing-a-patch.md step 5.

### Task 2: wiring, audio for recovery, patch packaging

**Files:**
- Modify: `upstream/subgen.py`: `handle_multiple_audio_tracks` (extract the pick), `gen_subtitles` faster-whisper branch, `asr_task_worker` faster-whisper branch, new `_pick_audio_track`, `_decode_mixed`, `_recovery_audio`, `_run_gap_recovery`
- Modify: `scripts/validate-patched.py` (`TEXT_CHECKS`)
- Create: `patches/port-19-gap-recovery.patch`; Modify: `patches/series`
- Test: `upstream/tests/subarr_port/test_gap_recovery.py` (append)

**Interfaces:**
- Consumes: everything Task 1 produces; existing `get_audio_tracks`, `get_audio_track_by_language`, `_track_lead_seconds(path, track_index) -> float`, `apply_timestamp_offset`.
- Produces:
  - `_pick_audio_track(audio_tracks: list, language) -> dict | None`: the exact selection `handle_multiple_audio_tracks` makes today (language match, else first non-commentary, else first); `handle_multiple_audio_tracks` calls it.
  - `_decode_mixed(file_path: str, track: dict, multi_track: bool, side_weight: float) -> "np.ndarray | None"`: ffmpeg `-map 0:<index>`, `_dialogue_pan` filter, `ac=1`, `ar=16000`, plus the same `adelay` lead pad `extract_audio_track_to_memory` applies when `multi_track`; None on any ffmpeg error or when `_dialogue_pan` returns None.
  - `_recovery_audio(file_path, audio_tracks, language, plain) -> "np.ndarray"`: the mixed array when the picked track has 5+ channels and `_decode_mixed` succeeds with a length within 1 s (16000 samples) of `plain`; otherwise `plain`, logging one INFO line naming the reason.
  - `_run_gap_recovery(model, words, audio, recovery_audio, fw_call, language, display_name) -> list`: `_find_gaps` → `_recover_gaps` → `_merge_words`; logs one INFO line `Gap recovery for <name>: <n> gap(s), <k> cue(s) recovered, dropped <a> by agreement, <g> by gates, <r> as runs`; returns `words` unchanged when there are no gaps.

- [ ] **Step 1: Write the failing tests:**
  - `test_pick_audio_track_shared_by_both_paths`: three tracks, language "fr" matches index 2 → `_pick_audio_track` returns index 2, and `handle_multiple_audio_tracks` (with `extract_audio_track_to_memory` monkeypatched to record its index) extracts index 2
  - `test_recovery_audio_uses_mix_for_51`: picked track `channels=6`, `_decode_mixed` monkeypatched to return an array of `len(plain)` → returns the mixed array
  - `test_recovery_audio_falls_back_when_mix_fails`: `_decode_mixed` returns None → returns `plain`
  - `test_recovery_audio_falls_back_on_length_mismatch`: mixed is 16001 samples shorter → returns `plain`
  - `test_recovery_audio_stereo_never_decodes`: `channels=2` → `_decode_mixed` not called
  - `test_gap_recovery_off_passes_original_object`: `GAP_RECOVERY=False`, gen_subtitles with stubbed model/IO → `model.transcribe` received the original path string; no `decode_audio` call
  - `test_gap_recovery_on_feeds_decoded_array`: `GAP_RECOVERY=True` → first `model.transcribe` call receives the array `decode_audio` returned; the recovered words appear in the written segments
  - `test_no_first_pass_words_no_recovery_calls`: on, first pass returns no segments → exactly one `model.transcribe` call
  - `test_vanilla_and_whispercpp_never_recover`: `kwargs_base="vanilla"` in an `/asr` task, and `transcribe_backend="whispercpp"` → no recovery calls
  - `test_asr_recovery_runs_before_offset`: `/asr` task with `audio_offset=10` → a recovered word at 100.0 s ends up at 110.0 s in the result

- [ ] **Step 2: Run and see them fail** (same command as Task 1 Step 2). Expected: FAIL on the missing names.

- [ ] **Step 3: Implement.** In both callers, only when `GAP_RECOVERY` and the faster-whisper backend and not vanilla: `audio = decode_audio(data)` when `data` is not already an ndarray, pass `audio` to the first `model.transcribe`, then after `extract_words`: `words = _run_gap_recovery(model, words, audio, recovery_audio, fw_call, info.language, display_name)` where `recovery_audio` is `_recovery_audio(...)` for file jobs and `audio` for `/asr`. Then `split_segments(words, ...)` as today. In `asr_task_worker` this sits before `apply_timestamp_offset`. Add `TEXT_CHECKS` entries `("def _recover_gaps", "port-19 gap recovery")` and `("GAP_RECOVERY = convert_to_bool", "port-19 gap recovery switch")`.

- [ ] **Step 4: Run the port suite and the validator**
  Run: `cd upstream && python -m pytest -q -p no:cacheprovider --timeout=60`, then from the repo root `python scripts/validate-patched.py` and `python -m pytest -q`
  Expected: all PASS, validator prints the two new checks OK.

- [ ] **Step 5: Package the patch (main session).** Commit inside `upstream` (`1901: gap recovery wiring`), squash 1900+1901 into one commit `port-19: gap recovery (re-listen to long VAD gaps, keep agreed lines)`, `format-patch` to `patches/port-19-gap-recovery.patch`, append to `patches/series`, reset the submodule to the pin, re-run `bash scripts/apply-patches.sh` + validator + both pytest runs from clean (docs/developing-a-patch.md steps 5-9). Commit `patches/`, `scripts/validate-patched.py` on `feat/gap-recovery`. `git show --stat HEAD` must list the patch file, series and validator.

### Task 3 (main session): the study, then release

- [ ] Write the negative-control list (Black Sun S03E02 6:30-10:30 plus three or more music/effects-only stretches, at least one 5.1) into `docs/gap-recovery-study/controls.md` BEFORE any run.
- [ ] Build a local image from the branch; run arms v5.0 vs v5.0 + `GAP_RECOVERY=1` in a throwaway container per `docs/phase5-study/run_study.sh` over the Phase 2 corpus, the two Judd clips and the controls.
- [ ] Pass rule from the spec: zero recovered cues on every control; corpus recall up; outside-authored share not up by more than 0.5 points; no-gap clips byte-identical. Tighten tunables on any control failure, never widen.
- [ ] After `2026.12.4-r1` is promoted stable (2026-12-16 or later): PR, release, then `GAP_RECOVERY=1` plus the tuned values on `subgen-next` with Judd.
