"""#83: the image ships Ubuntu's ffmpeg rebuilt with one upstream fix.

Ubuntu 24.04 has ffmpeg 6.1.1, which puts sound of one channel into another when
it decodes E-AC3 7.1 (FFmpeg ticket 11321). These rules keep the rebuilt packages
in the image, and keep a later Ubuntu version from replacing them unnoticed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "docker" / "Dockerfile"
PATCH = ROOT / "docker" / "ffmpeg-eac3-downmix.patch"
STAGING = (
    ROOT / "scripts" / "build.sh",
    ROOT / ".github" / "workflows" / "release.yml",
)

BIND = "--mount=type=bind,from=ffmpeg,source=/debs,target=/debs"
CHECK = (
    "&& dpkg-query -W -f='${Version}\\n' ffmpeg libavcodec60 libavformat60"
    " | grep -c '+subarr' | grep -qx 3"
)


def _stages(text: str) -> tuple[list[str], list[str]]:
    """Instructions of the ffmpeg stage and of the shipped stage, comments dropped."""
    joined = re.sub(r"(?m)^\s*#.*\n", "", text).replace("\\\n", " ")
    ins = [re.sub(r"\s+", " ", s).strip() for s in joined.splitlines() if s.strip()]
    froms = [i for i, s in enumerate(ins) if s.startswith("FROM ")]
    assert len(froms) == 2, f"expected the ffmpeg stage and the image: {froms}"
    return ins[froms[0] : froms[1]], ins[froms[1] :]


def check_stage(text):
    build, _ = _stages(text)
    assert build[0] == "FROM ubuntu:24.04 AS ffmpeg", build[0]
    runs = " ".join(s for s in build if s.startswith("RUN"))
    assert re.search(r"patch -p1 --fuzz=0 < /ffmpeg-eac3-downmix\.patch", runs), runs
    assert "+subarr" in runs, "the rebuilt packages need their own version"
    assert "|| true" not in runs, runs
    assert any(re.match(r"ARG FFMPEG_VERSION=\S+ubuntu\S+$", s) for s in build), (
        "the Ubuntu version is not pinned"
    )


def check_image_uses_it(text):
    _, image = _stages(text)
    installs = [s for s in image if s.startswith("RUN") and "apt-get install" in s]
    assert len(installs) == 1, installs
    assert BIND in installs[0], "the rebuilt packages are not mounted"
    assert re.search(r"apt-get install [^&]*/debs/\*\.deb", installs[0]), installs[0]
    assert not re.search(r"apt-get install [^&]*\sffmpeg\s", installs[0]), (
        "Ubuntu's own ffmpeg is installed by name"
    )
    assert not any("from=ffmpeg" in s and s.startswith("COPY") for s in image), (
        "a COPY would ship the packages in a layer"
    )


def check_an_update_cannot_replace_it(text):
    _, image = _stages(text)
    upgrades = [s for s in image if s.startswith("RUN") and "apt-get upgrade" in s]
    assert len(upgrades) == 1, upgrades
    after = upgrades[0].split("apt-get upgrade", 1)[1]
    assert CHECK in after, "nothing checks the ffmpeg version after the upgrade"
    assert "||" not in after, after


CHECKS = (check_stage, check_image_uses_it, check_an_update_cannot_replace_it)


@pytest.mark.parametrize("check", CHECKS)
def test_the_dockerfile_ships_the_fixed_ffmpeg(check):
    check(DOCKERFILE.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("check", "old", "new"),
    [
        (check_stage, "\nFROM nvidia/", "\nFROM scratch\nFROM nvidia/"),
        (check_stage, "--fuzz=0", "--fuzz=3"),
        (check_stage, "+subarr", ""),
        (check_stage, "ARG FFMPEG_VERSION=", "ARG OTHER="),
        (check_image_uses_it, "/debs/*.deb", "ffmpeg"),
        (check_image_uses_it, "/debs/*.deb", "/debs/*.deb ffmpeg"),
        (check_image_uses_it, BIND, "--mount=type=tmpfs,target=/debs"),
        (check_an_update_cannot_replace_it, "grep -qx 3", "grep -qx 3 || true"),
        (check_an_update_cannot_replace_it, "&& dpkg-query", "&& echo dpkg-query"),
    ],
)
def test_a_broken_copy_is_refused(check, old, new):
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert old in text, f"fixture text not found: {old!r}"
    with pytest.raises(AssertionError):
        check(text.replace(old, new))


def test_the_patch_is_the_upstream_fix():
    lines = PATCH.read_text(encoding="utf-8").splitlines()
    assert any("0e07a70611dc109f4e84895ffc79827a91edc045" in line for line in lines)
    changed = [s for s in lines if re.match(r"[+-](?![+-])", s)]
    assert changed == ["-    s->downmixed = 1;", "+    s->downmixed = 1;"], changed


@pytest.mark.parametrize("path", STAGING, ids=lambda p: p.name)
def test_every_staging_site_copies_the_patch(path):
    assert re.search(
        r"(?m)^\s*cp docker/ffmpeg-eac3-downmix\.patch build/$",
        path.read_text(encoding="utf-8"),
    ), f"{path.name} does not stage the ffmpeg patch"
