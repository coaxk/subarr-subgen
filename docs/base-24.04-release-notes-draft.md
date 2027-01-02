# Release notes draft: v2026.12.4-r4 (v5.3)

**New base image: Ubuntu 24.04 and Python 3.12.** subgen itself does not change: same upstream version, same
settings, same API.

## Why

Python 3.10 has reached its upstream end of life, and packages are dropping it: the fix for a HIGH finding in
`filelock` needs a newer Python. This image has `filelock` 4.7.0 and the current Ubuntu security updates.

## What you will notice

- **One full download of about 3.5 GB.** Every layer is new.
- **Python 3.10 -> 3.12, ffmpeg 4.4 -> 6.1.1.**
- **Files mounted into `/usr/local/lib/python3.10/...` no longer have any effect.** Mount them into
  `/opt/venv/lib/python3.12/site-packages/...`.
- With `PUID=99` the log can show a `useradd` warning about the uid range. It is harmless.
- On files with several audio tracks, a few words can differ from r3: the new ffmpeg rounds some audio samples
  differently, by at most one step. Files with one audio track gave identical subtitles in our tests.

## ffmpeg

Ubuntu's ffmpeg 6.1.1 decodes 7.1 Dolby Digital Plus (E-AC3) audio wrongly
([FFmpeg ticket 11321](https://trac.ffmpeg.org/ticket/11321)). This image has the same Ubuntu package, rebuilt with
the one-line upstream fix. `ffmpeg -version` shows `+0subarr1`.

## Going back

Pin `ghcr.io/coaxk/subarr-subgen:2026.12.4-r3`. Models and settings work with both images.
