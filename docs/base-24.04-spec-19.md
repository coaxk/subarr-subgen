# Spec 19: base image on Ubuntu 24.04 / Python 3.12 (#83)

2027-01-02 (Australia/Sydney). Status: spec-checked once, findings folded in; nothing built for release yet. Release `v2026.12.4-r4`, patch rev **v5.3**. Same upstream pin (`5a33d42`), same
behaviour patches as r3. Ships on its own, before the port to 2026.12.21 (decision D4 in
`port-2026.12.2-plan.md`, order confirmed 2027-01-02).

Why now: every fixed `filelock` needs Python 3.11 or newer, the image has 3.10 (end of life October 2026), and
the exception in `.trivyignore.yaml` expires on **2027-01-31**. The rebuild also clears #112.

## 1. What was measured

A throwaway image was built on 2027-01-02 from our patched tree with the changes of section 3, and compared
with the published r3.

| Check | Result |
|---|---|
| Build | passes; `pip check` finds nothing broken |
| Python packages | 43 in place of 44. Only two lines differ: `filelock` 3.32.3 -> 4.7.0, and `exceptiongroup` gone (only needed below Python 3.11) |
| CUDA packages (`libcublas-12-9`, `libcudnn9-cuda-12`, `libnccl2`, `cuda-libraries-12-9`) | same versions as r3. `apt-get upgrade` holds back newer ones in both |
| Python / ffmpeg / gosu | 3.10.12 -> 3.12.3 / 4.4.2 -> 6.1.1 / 1.14 -> 1.17 |
| GPU visible to CTranslate2 | yes, same compute types as r3 |
| Security packages pending after the build | 0 |
| trivy, HIGH and CRITICAL with a fix, **no** exception file | new: 0 findings, exit 1 not raised. Control, r3: `filelock` CVE-2026-112940, exit 1 |
| User and group for PUID/PGID unset, 1000:1000, 1000:100, 99:100, 1001:1001, 0:0 | same `id` and `HOME` as r3 in all six; Python imports and `/cache` and `/subgen` are writable |
| ffmpeg, 12 films, 30 s each, default track / track 0 / track 1 (31 extractions; AAC, AC3, E-AC3, DTS, TrueHD, Opus, MP3) | same stream chosen and same length in all 31. 12 are identical, 19 differ by at most 1 step of 32768 |
| Download size | 3.53 GB, same as r3. No layer is shared, so users download all of it once |
| Start as the app, tiny model on the CPU, `PUID=1000 PGID=100` | `/status` and `/queue` answer, processes run as 1000:100, no error in the log |
| Start with `--user 1000:1000` | works, `python3` is the venv's |
| `docker stop` | killed after the grace period (exit 137) on r3 **and** on the new image: `launcher.py` is PID 1 and ignores the signal. Not caused here; upstream `7c54be3` fixes it, so the port brings the fix |
| trivy with `vulnerabilities: []` | accepted; still exits 1 on r3 |
| Full suite of the patched tree on Python 3.12 | 848 passed, 16 skipped |

**Not measured yet:** transcription on the GPU (section 6).

## 2. Decisions

1. **A venv at `/opt/venv`.** Ubuntu 24.04 refuses a plain `pip install`, and `--break-system-packages` can
   overwrite files apt owns. `PATH` starts with `/opt/venv/bin`, so `python3` in `CMD`, in the build checks and in
   `docker exec` is the venv's.
2. **Remove the `ubuntu` user.** The base ships one with uid and gid 1000. `entrypoint.sh` creates a user only when
   the uid is free, so `PUID=1000 PGID=100` would run with group 1000 and write files with the wrong group.
3. **New ids for the apt cache mounts.** `/var/cache/apt` and `/var/lib/apt` are cache mounts shared between local
   builds under an id that defaults to the path. Without new ids, a machine that built the 22.04 image would hand
   its package state to the 24.04 build. This is the cache that left setuptools behind on 2026-12-08.
4. **No other version moves.** numpy 2.2.6 and onnxruntime 1.23.2 stay although Python 3.12 allows newer ones, and
   watchdog stays at 6.0.0 (the port moves it). One change per release keeps the gate readable.
5. **`filelock==4.7.0`.** 4.2.1 fixes the HIGH finding, 4.3.0 the moderate and low ones that followed.
6. **Ubuntu's ffmpeg, rebuilt with one upstream line** (added 2027-01-02 after the gate, decided by Judd). ffmpeg
   6.1.1 decodes E-AC3 7.1 wrongly (FFmpeg ticket 11321, a regression after 5.1, fixed in 7.1.1 by 0e07a70611; no
   6.1 release has it). subgen decodes with ffmpeg only when a file has more than one audio track; other files go
   through PyAV. On the one such film in a sample of 200, 17.3% of the words changed against r3, and 2.3 to 5.1%
   from one-step rounding or noise alone. A separate build stage rebuilds the Ubuntu package with the same options
   and version suffix `+0subarr1`, on a base pinned by digest; the image installs those packages from a bind mount. The Ubuntu version is pinned
   and the security `RUN` fails the build when an update replaces the packages. Cost: about 10 minutes for a build
   without a cache. Drop the stage when the base carries ffmpeg 7.1.1 or newer.

## 3. `docker/Dockerfile`

- `FROM nvidia/cuda:12.9.1-cudnn-runtime-ubuntu24.04`
- New, before the first `RUN`: `ENV PATH=/opt/venv/bin:$PATH`. Until the venv exists, `python3` is the system one.
- Both apt `RUN`s: the mounts become `type=cache,id=noble-apt-cache,target=/var/cache/apt,sharing=locked` and
  `type=cache,id=noble-apt-lib,target=/var/lib/apt,sharing=locked`.
- Package install: `python3-venv` in place of `python3-pip`; the same `RUN` ends with `&& userdel -r ubuntu`.
  It must fail the build if that user is missing: then the base changed and this needs another look.
- Requirements `RUN`, in this order, in one layer:
  `/usr/bin/python3 -m venv /opt/venv`, `python3 -m pip install -U -r /requirements.txt -c /constraints.txt`,
  `python3 -m pip check`, `python3 -m pip uninstall -y pip`.
- Security `RUN`: keep `apt-get purge -y --auto-remove` and its six names, and add `python3-venv python3.12-venv
  python3-pip-whl python3-setuptools-whl`. apt on 24.04 accepts all ten (measured; names that are not installed are
  skipped). Run the check for `pip`, `setuptools`, `pkg_resources` and `wheel` twice: with `python3` (the venv) and
  with `/usr/bin/python3`.
- Nothing else changes: same order of layers, same `ENV`, `CMD` and `ENTRYPOINT`.
- Comments: rewrite those that say 22.04, python3.10, jammy, distutils or lib2to3. Add the reason for the venv, the
  `userdel` and the cache ids. Leave the history of #27, #63 and #73.

## 4. Other files

- `docker/constraints.txt`: `filelock==4.7.0`, drop `exceptiongroup`, update the header (provenance: first image on
  24.04; the note on the apt setuptools). Then run `scripts/gen-constraints.sh` on the built image: its output must
  equal the 43 pins exactly.
- `scripts/gen-constraints.sh`: only its comment on `/usr/lib` and `/usr/local` changes (the venv sees neither).
- `.trivyignore.yaml`: delete the filelock entry. Keep the file with its header and `vulnerabilities: []`, because
  `security.yml` names it twice.
- `.github/workflows/pr.yml`, job `patches`: Python `3.11` -> `3.12`, so the suite runs on the version we ship.
  `release.yml` (apply and validate): the same. `security.yml` does not change.
- `.github/workflows/image-staleness.yml`: no change. It matches `-security`, which 24.04 uses too.
- Patch `port-22-patch-rev-v5.3.patch`, subject `0075: bump patch rev to v5.3`, same shape as port-21: the rev line in
  `subgen.py` and `test_t01_header`. Add it last in `patches/series`. Made as a commit on `port/2026.12.4` in the
  source clone that spec 18 names (`~/port-1221` in WSL, tip 0074), then `git format-patch`. port-19 / 0073 stay reserved for #105.
- `scripts/validate-patched.py`: rev needle and label to v5.3 / 0075.
- `RELEASES.md`: new top row, v5.2 becomes `superseded`. Release notes, as `docs/base-24.04-release-notes-draft.md`: one full download of about
  3.5 GB; Python and ffmpeg versions; anyone who mounts files into `/usr/local/lib/python3.10` must change the path
  to `/opt/venv/lib/python3.12/site-packages`; go back by pinning `2026.12.4-r3`.

## 5. Tests

T6 extends the purge test in `tests/test_dockerfile_layers.py`. The others are in the new `tests/test_base_image.py`,
where the order is T1 base, T2 venv, T3 pip, T4 user, T5 cache ids, T6 constraints, T7 exception, T8 CI Python version.

Each is written first and seen red on the current Dockerfile, or on a copy with the named line broken.

| Test | Asserts | Red on |
|---|---|---|
| T1 base | one `FROM`, exactly the tag above | current file |
| T2 venv | `PATH` is set to `/opt/venv/bin:$PATH` before the first `RUN`; the requirements `RUN` creates `/opt/venv` with `/usr/bin/python3` before its `pip install`; no instruction holds `--break-system-packages` | current file |
| T3 pip leaves in its own layer | `pip uninstall -y pip` is in the requirements `RUN`, after the install and after `pip check`; the steps are joined by `&&` only, no `\|\|` and no `;` | copies: without the uninstall; with `pip check \|\| true` |
| T4 user | the first apt `RUN` ends with exactly `&& userdel -r ubuntu` and holds no `\|\|` and no `;` | current file |
| T5 cache ids | the two apt `RUN`s exist and each holds both full mount strings of section 3 | current file |
| T6 purge (extends `test_pip_setuptools_and_wheel_are_purged_by_name_and_checked`) | the purge holds all ten names, compared as whole words split on spaces (`python3-pip` must not match inside `python3-pip-whl`); the check appears once after ` python3 -c` and once after `/usr/bin/python3 -c`; the order rules and "no install afterwards" stay | current file; copies with one of the two checks removed |
| T7 constraints | `filelock==4.7.0`; no `exceptiongroup` | current file |
| T8 exception gone | `.trivyignore.yaml` exists, since `security.yml` names it, and holds no `filelock` and no `expired_at` | current file |

`tests/test_ffmpeg_fix.py` locks decision 6. Both older files now read the last stage of the Dockerfile only.

All other tests in `tests/test_dockerfile_layers.py` pass **unchanged**. Needing to edit one is a reason to stop and report.

## 6. Image checks and gate

Reference = the published `2026.12.4-r3`. Candidate = the image built from the branch. Throwaway containers
with their own network and model volume. `subgen-next` and its volume are not touched.

1. Repeat the checks of section 1 on the candidate: packages, CUDA versions, the six PUID/PGID pairs, trivy without an
   exception and with r3 as the control. Add one start as a non-root user (`--user 1000:1000`).
2. **ffmpeg on real files.** At least 30 films from the library, one or more for each audio codec and container that
   `ffprobe` finds in a sample of 200. Shapes: default track; `0:a:N` (language detection); `0:<absolute index>`
   (`extract_audio_track_to_memory`) with and without the `adelay` filter, including one film whose track starts more
   than 0.02 s late, made by remuxing if none is found; the 30 s language sample. Also `ffprobe` JSON: the fields
   `subgen.py` reads are equal. Bar: same stream, same length, no sample more than 1 step apart.
3. **Transcription.** The corpus: 36 WAV clips, task `transcribe` (the study runner's default), large-v3, the other
   settings of `subgen-next`. r3 and the candidate, two runs each. Based on `docs/phase5-study`, whose scripts need
   these edits: the scratch path, the tools image, the reference image, the arm names in `score.py`, and a **new** comparison of r3
   with the candidate (today it only compares two runs of one image). Every arm starts with an empty output folder,
   because the runner skips clips that already have an SRT, and must end with 36 SRTs; "0 of 0 identical" is a failure.
   Bar: all 36 **byte-identical** between r3 and the candidate, as in the v4.31 CUDA move.
4. **End to end from video.** The corpus never uses ffmpeg's film decoders. So: the first 10 minutes of 5 films with AC3,
   E-AC3, DTS, TrueHD and AAC tracks, copied without re-encoding to a scratch folder and sent through `/batch`, task
   `translate` as on `subgen-next`. r3 twice, the candidate once. Bar: same cues with the same text, start and end
   times within 0.05 s. If the two r3 runs differ from each other, that is reported and the bar is their own spread.
   **Corrected 2027-01-02:** clips with one audio track never reach ffmpeg, so the same clips are also run with the
   track twice, plus four 10-minute parts of a 7.1 E-AC3 film, and the log must say `Using audio track` for each.
   Identical text is not reachable on that route: one-step noise on r3's own audio changes 1.2 to 6.1% of the words.
   The bar there: no sample more than 1 step from r3, and no more words changed than that noise changes.
   **A missed bar here or in check 3 stops the release:** explain it, score it with D6 (share of cues over 25 CPS,
   +2.0pp; 35 clips, one is excluded in `score.py`), and Judd decides.
5. **Upgrade and way back.** Start the candidate, then r3 again, on a **copy** of the live model volume: it holds the
   models, `cuda_cache` and `subgen_probe_cache.db`. Both must load the model without a download and answer `/queue`.
   Facts cached by ffprobe 4.4 stay in use after the upgrade; check 2 shows the fields are equal.
6. Run `tests/smoke_*.py` in the candidate the way their headers say.
7. Runs: outside 04:00 to 10:00 Sydney, when the GPU is busy. `/queue` capabilities equal r3 apart from the rev and
   release tag. `docker stop` behaves as on r3 (section 1). No new error line in the log.

No transcript, film name or container log is committed: this repo is public.

## 7. Release

1. Order: cold review of the diff against this spec, the PR with green checks (`security.yml` runs without the
   exception), the gate, Judd's yes on its numbers, merge, and the tag `v2026.12.4-r4` straight after. Merge and tag
   stay together: subarr's update check reads `RELEASES.md`, so a merged row would offer an image that does not exist.
2. The tag moves `:latest` and `:2026.12.4` at once. Only `:stable` waits.
3. After the release: `apt list --upgradable` and trivy on the published image, not on a rebuild. Then `subgen-next` moves to r4, also with
   Judd's OK. Going back is the r3 tag.
4. The 7-day soak applies before `:stable` moves: a new base is not a plain security rebuild. Until then `:stable`
   stays where it is. Close #83 and #112 when r4 is published.

Stop and report when: a pin other than the two named has to move; a test needs an edit that sections 4 and
5 do not name; any check of section 6 misses its bar.

## 8. Not in this release

Upstream 2026.12.21, watchdog 7, newer numpy or onnxruntime, newer CUDA, arm64.
