# subarr-subgen — patched McCloudS/subgen image.
#
# Layer structure mirrors upstream's Dockerfile (apt + pip in separate
# layers for cache efficiency). NOTE: this image bumps the CUDA base to 12.8
# (upstream is still on 12.3) — see the FROM line. Build context is build/,
# which scripts/build.sh produces by:
#
#   1. cp -a upstream/. build/   (vanilla source tree)
#   2. apply patches in build/   (via apply-patches.sh in upstream/, then
#      build.sh recopies the patched tree)
#
# So when this Dockerfile COPYs subgen.py, it's the patched one.
#
# Differs from upstream Dockerfile by:
#   - CUDA base bumped 12.3 -> 12.8 (Blackwell/sm_120 support — see below)
#   - adding OCI image labels for version/source provenance
#   - taking UPSTREAM_VERSION + PATCH_REV build-args
#
# Same deps, same entrypoint, same CMD — drop-in.

# [#83] Ubuntu 24.04 ships ffmpeg 6.1.1, which decodes E-AC3 7.1 wrongly: short
# bursts of one channel land in another, the centre channel included (FFmpeg
# ticket 11321). Measured 2027-01-02 on a real film: 17% of the words changed
# against the 22.04 image, 2 to 5% from rounding noise alone. Fixed upstream in
# 7.1.1 by one line; no 6.1 release has it. So this stage rebuilds Ubuntu's own
# package, same options, with that line. Nothing else of the stage is shipped.
#
# The version is pinned on purpose. When Ubuntu publishes a newer ffmpeg, the
# check in the security upgrade layer below fails the build: set the new version
# here, and drop the stage once Ubuntu carries the fix. The profiles leave out
# the tests, the documentation and the -extra libraries, which we do not install.
# Without -extra the packages depend on each other by minimum version, not by exact
# version, so that check covers all nine. The suffix +0subarr1 sorts above
# Ubuntu's version and below its later ones, +esm builds included.
#
# The base is pinned by digest because this build is not reproducible bit for bit:
# a moved tag would rebuild the packages, and users would download the apt and
# venv layers again, about 345 MB (#63). For the same reason no per-release or
# per-day ARG belongs in this stage.
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS ffmpeg
ARG FFMPEG_VERSION=7:6.1.1-3ubuntu5
# Empty means every core; set it on a machine that has other work to do.
ARG FFMPEG_JOBS=
ENV DEBIAN_FRONTEND=noninteractive \
    DEB_BUILD_PROFILES="nocheck nodoc pkg.ffmpeg.noextra" \
    DEB_BUILD_OPTIONS="nocheck nodoc noautodbgsym"
RUN sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/ubuntu.sources \
    && apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends dpkg-dev > /dev/null \
    && apt-get build-dep -y -qq --no-install-recommends \
        -P nocheck,nodoc,pkg.ffmpeg.noextra "ffmpeg=${FFMPEG_VERSION}" > /dev/null
WORKDIR /src
RUN apt-get source -qq "ffmpeg=${FFMPEG_VERSION}" && mv ffmpeg-*/ ffmpeg
COPY ffmpeg-eac3-downmix.patch /
RUN cd ffmpeg \
    && patch -p1 --fuzz=0 < /ffmpeg-eac3-downmix.patch \
    && printf 'ffmpeg (%s+0subarr1) noble; urgency=medium\n\n  * Backport FFmpeg 0e07a70611 (ticket 11321).\n\n -- subarr-subgen <noreply@github.com>  Fri, 01 Jan 2027 00:00:00 +0000\n\n' "${FFMPEG_VERSION}" > /tmp/changelog \
    && cat debian/changelog >> /tmp/changelog \
    && cp /tmp/changelog debian/changelog \
    && { DEB_BUILD_OPTIONS="${DEB_BUILD_OPTIONS} parallel=${FFMPEG_JOBS:-$(nproc)}" dpkg-buildpackage -B -uc -us > /tmp/build.log 2>&1 \
        || { tail -60 /tmp/build.log; exit 1; }; } \
    && mkdir /debs \
    && for p in ffmpeg libavcodec60 libavdevice60 libavfilter9 libavformat60 libavutil58 libpostproc57 libswresample4 libswscale7; do \
        cp "../${p}_"*.deb /debs/ || exit 1; done \
    && ls -l /debs

# CUDA 12.8 base (was 12.3.2-base): CUDA 12.3's cuBLAS has no sm_120 kernels, so
# every transcription fails with CUBLAS_STATUS_NOT_SUPPORTED on NVIDIA Blackwell
# / RTX 50xx GPUs (#163) — CTranslate2 4.5+ has the Blackwell kernels but the
# cuBLAS underneath was too old. 12.8 ships sm_120 cuBLAS; the cudnn-runtime
# flavour also bundles cuBLAS + cuDNN at the matching version (the old -base
# relied on whatever cuBLAS happened to be present).
# [#27] 12.8 -> 12.9 was made for torch's cu129 wheels. The image no longer
# ships torch (see NO TORCH below); the base stays at 12.9.1 because that is
# the cuBLAS and cuDNN pair the GPU checks ran on.
# [#83] ubuntu22.04 (Python 3.10) -> ubuntu24.04 (Python 3.12), same CUDA 12.9.1:
# every filelock release that fixes CVE-2026-112940 needs Python 3.11 or newer.
FROM nvidia/cuda:12.9.1-cudnn-runtime-ubuntu24.04

# [#83] The Python packages live in a venv: Ubuntu 24.04 refuses a plain
# `pip install` into the system Python. This PATH makes `python3` the venv's in
# every later RUN, in CMD and in `docker exec`. Until the venv exists it is the
# system one.
ENV PATH=/opt/venv/bin:$PATH

# [#63] LAYER ORDER IS A DOWNLOAD-SIZE DECISION. Every layer below a changed
# instruction is rebuilt and becomes a NEW blob users must pull. Until r10 the
# release tag was declared at the top of this file, so every release rebuilt
# apt and the 4 GB torch layer and users re-downloaded ~4.4 GB for a one-line
# patch (measured on GHCR: r8->r9 and r9->r10 both). Order is now: stable and
# heavy first (packages, requirements), the per-build security
# upgrade in its own small layer, app files, and release metadata LAST.
# tests/test_dockerfile_layers.py locks this.

# Apt packages — installed, NOT upgraded here. The upgrade lives in its own
# later layer so refreshing security patches never rebuilds the package layers.
#
# [#83] The cache mounts carry an id per Ubuntu release. The default id is the
# path, so a machine that built the 22.04 image would hand its package state to
# this build. The base also ships a user `ubuntu` with uid and gid 1000, and
# entrypoint.sh creates a user only when the uid is free: with PUID=1000
# PGID=100 files would get group 1000. A base without that user fails the build.
RUN --mount=type=cache,id=noble-apt-cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=noble-apt-lib,target=/var/lib/apt,sharing=locked \
    --mount=type=bind,from=ffmpeg,source=/debs,target=/debs \
    apt-get update && apt-get install -y --no-install-recommends \
        /debs/*.deb python3 python3-venv curl gosu tzdata \
    && userdel -r ubuntu

# NO TORCH (2026-12-08, upstream 2026.12.4). Upstream dropped stable-ts, the only
# thing here that needed torch and torchaudio, and its requirements no longer
# list either. cuBLAS and cuDNN come from the cudnn-runtime base above, which is
# what CTranslate2 loads. Measured on a real GPU, same clip, base model, float16,
# with and without torch: identical subtitles, the same VRAM loaded and after an
# unload, image 9.47 GB against 21 GB. The setuptools pin went with it: nothing
# left in the image needs setuptools.

# App dependencies — only rebuilds when requirements.txt changes.
#
# [#73] CONSTRAINED. Upstream's requirements.txt is nine bare names with no
# versions, so this layer used to resolve against whatever PyPI held that day.
# On 2026-09-24 the index moved and pip's resolvelib graph weighting began
# crashing on the result — `assert len(weights) == expected_node_count`, after
# every download had finished — so every UNCACHED build failed. pr.yml and
# security.yml went red, meaning trivy scanned nothing for two days, while
# release.yml stayed green purely on a registry cache hit for this layer. A
# release path that only works while a cache is warm fails exactly when you
# want to cut a release.
#
# constraints.txt is read out of a published, verified image rather than a fresh
# resolve (scripts/gen-constraints.sh), so what is pinned is what has actually
# run. ⚠ The COPY below is load-bearing as a GUARD: the context is staged in
# two places (scripts/build.sh and release.yml's inline stage step), and a COPY
# of a missing file is a hard build failure — so a staging site that forgets
# constraints.txt cannot quietly go back to building unpinned.
COPY requirements.txt constraints.txt /
RUN --mount=type=cache,target=/root/.cache/pip \
    /usr/bin/python3 -m venv /opt/venv \
    && python3 -m pip install -U -r /requirements.txt -c /constraints.txt \
    && python3 -m pip check \
    && python3 -m pip uninstall -y pip

# Refuse to build an image that cannot run subgen, or one that grew torch back.
# A dependency that starts pulling torch would add about 4 GB without a word;
# the find_spec asserts name it. The imports are the ones subgen needs on the
# faster-whisper backend.
RUN python3 -c "import importlib.util as u, faster_whisper, ctranslate2, av; \
print('faster-whisper', faster_whisper.__version__, 'ctranslate2', ctranslate2.__version__, 'av', av.__version__); \
assert u.find_spec('torch') is None, 'torch is installed'; \
assert u.find_spec('torchaudio') is None, 'torchaudio is installed'; \
assert u.find_spec('stable_whisper') is None, 'stable_whisper is installed'"

# Security upgrade — its own layer, AFTER the heavy ones. `apt-get upgrade`
# pulls base-image security patches (the cuda:12.8 base shipped gnupg
# 2.2.27-3ubuntu2.1, flagged HIGH by trivy as CVE-2025-68973). With a
# persistent build cache this RUN would otherwise be a cache hit for days and
# silently stop shipping patches (the subarr GHA-cache lesson). APT_REFRESH is a
# date passed by every build; the `echo` that REFERENCES it is what makes a new
# date a cache miss. It looks like dead weight. It is not.
#
# pip and everything apt can install with it (setuptools, pkg-resources, wheel,
# distutils, lib2to3, and the venv packages with their bundled wheels) are purged
# BY NAME; names that are not installed are skipped. `--auto-remove` alone is not
# enough: apt keeps its auto-installed marks in /var/lib/apt/extended_states,
# and /var/lib/apt is a cache mount shared between builds, so on 2026-12-08 one
# of two local builds of the same Dockerfile still had setuptools and wheel.
# The venv's own pip is uninstalled in the requirements layer. The checks fail a
# build where the venv or the system Python can still import any of them.
ARG APT_REFRESH=0
RUN --mount=type=cache,id=noble-apt-cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=noble-apt-lib,target=/var/lib/apt,sharing=locked \
    echo "apt-refresh=${APT_REFRESH}" \
    && apt-get update && apt-get upgrade -y \
    && apt-get purge -y --auto-remove python3-pip python3-setuptools python3-wheel python3-pkg-resources python3-distutils python3-lib2to3 \
        python3-venv python3.12-venv python3-pip-whl python3-setuptools-whl \
    && rm -rf /var/lib/apt/lists/* \
    && dpkg-query -W -f='${Version}\n' ffmpeg libavcodec60 libavdevice60 libavfilter9 libavformat60 libavutil58 libpostproc57 libswresample4 libswscale7 \
        | grep -c '+0subarr' | grep -qx 9 \
    && python3 -c "import importlib.util as u; left = [n for n in ('pip', 'setuptools', 'pkg_resources', 'wheel') if u.find_spec(n)]; assert not left, left" \
    && /usr/bin/python3 -c "import importlib.util as u; left = [n for n in ('pip', 'setuptools', 'pkg_resources', 'wheel') if u.find_spec(n)]; assert not left, left"

WORKDIR /subgen

# App files last — changes here don't bust the layers above.
# subgen.py is the PATCHED version (apply-patches.sh has already run).
COPY launcher.py subgen.py language_code.py /subgen/

RUN mkdir -p /cache && chmod 777 /cache

ENV XDG_CACHE_HOME=/cache \
    HF_HOME=/cache/huggingface \
    MPLCONFIGDIR=/cache/matplotlib \
    PYTHONUNBUFFERED=1

# The backend is named, never left to upstream's auto-detection, and the
# on-disk queue file is off.
ENV TRANSCRIBE_BACKEND=faster-whisper \
    QUEUE_FILE=""

# [r9] Bake the Phase-1 kwargs research as the image default. These are the
# hardware-INDEPENDENT anti-failure settings (hallucination/looping fixes,
# each issue-cited in coaxk/subarr-subgen docs): temperature ladder re-enables
# Whisper's fallback, log_prob -0.8 tightens the hallucination gate,
# length_penalty 1.0 stops hallucinated bursts being cheaper than full
# transcriptions (faster-whisper #569), VAD timing fixes over-merging
# (faster-whisper #477). Overridable: any SUBGEN_KWARGS you set wins.
# Contested knobs (condition_on_previous_text=false, VAD timing) are called
# out in the r9 release notes.
#
# [r10] VAD threshold 0.5 -> 0.35 (subarr#543). At 0.5 the Silero pre-filter cut
# whispered and under-score dialogue before Whisper saw it. #171 Phase 2 corpus,
# baseline run twice byte-identical (zero noise): authored-subtitle recall
# 72.63% -> 74.18%, share of captioning outside authored subs flat at ~24.3%,
# 0.30 bought nothing more. no_speech_threshold was ruled out (0.6 -> 0.4 gave
# byte-identical output). Locked by tests/test_baked_kwargs.py.
ENV SUBGEN_KWARGS='{"no_speech_threshold": 0.6, "vad_filter": true, "vad_parameters": {"threshold": 0.35, "min_speech_duration_ms": 250, "min_silence_duration_ms": 500, "speech_pad_ms": 600}, "condition_on_previous_text": false, "beam_size": 5, "patience": 1.0, "length_penalty": 1.0, "repetition_penalty": 1.05, "no_repeat_ngram_size": 3, "compression_ratio_threshold": 2.4, "log_prob_threshold": -0.8, "temperature": [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]}'

# [r9] The one per-language override that survived the 17-override prune
# (JA subtitle convention plausibly matches the longer length_penalty).
ENV SUBGEN_KWARGS_LANG_JA='{"patience": 1.0, "length_penalty": 1.3}'

# [#63] Release metadata LAST. A changed ARG is a cache miss for every later
# instruction, so declaring these at the top rebuilt every layer on every
# release. Here they touch nothing but metadata.
ARG UPSTREAM_VERSION=unknown
ARG PATCH_REV=unknown
# [r9 / subarr#224] The GHCR release tag this image was built from
# (e.g. v2026.05.3-r9). Emitted in the /queue caps body as
# subarr_subgen_release_tag so subarr's update check compares
# like-for-like instead of patch-rev vs date-tag (which made every
# install show a permanent fake "update available").
ARG RELEASE_TAG=dev
ENV SUBARR_SUBGEN_RELEASE_TAG="${RELEASE_TAG}"

LABEL org.opencontainers.image.title="subarr-subgen"
LABEL org.opencontainers.image.description="McCloudS/subgen + subarr-required patches"
LABEL org.opencontainers.image.source="https://github.com/coaxk/subarr-subgen"
LABEL org.opencontainers.image.licenses="MIT"
LABEL subarr.subgen.upstream_version="${UPSTREAM_VERSION}"
LABEL subarr.subgen.patch_rev="${PATCH_REV}"
LABEL subarr.subgen.release_tag="${RELEASE_TAG}"
LABEL subarr.subgen.upstream_source="https://github.com/McCloudS/subgen"

COPY entrypoint.sh /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python3", "launcher.py"]
