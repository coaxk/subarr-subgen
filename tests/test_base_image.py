"""#83: Ubuntu 24.04 / Python 3.12 base, venv, and the checks that lock them."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "docker" / "Dockerfile"
CONSTRAINTS = ROOT / "docker" / "constraints.txt"
TRIVYIGNORE = ROOT / ".trivyignore.yaml"
SECURITY = ROOT / ".github" / "workflows" / "security.yml"
PR = ROOT / ".github" / "workflows" / "pr.yml"
RELEASE = ROOT / ".github" / "workflows" / "release.yml"

BASE = "FROM nvidia/cuda:12.9.1-cudnn-runtime-ubuntu24.04"
VENV_ENV = "ENV PATH=/opt/venv/bin:$PATH"
VENV_STEP = "/usr/bin/python3 -m venv /opt/venv"
APT_CACHE_MOUNTS = (
    "--mount=type=cache,id=noble-apt-cache,target=/var/cache/apt,sharing=locked",
    "--mount=type=cache,id=noble-apt-lib,target=/var/lib/apt,sharing=locked",
)


def _instructions(text: str) -> list[str]:
    """Dockerfile instructions with line continuations joined and comments dropped."""
    out: list[str] = []
    buf = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if not buf and (not line.strip() or line.lstrip().startswith("#")):
            continue
        if line.lstrip().startswith("#"):
            continue
        if line.endswith("\\"):
            buf += line[:-1] + " "
            continue
        buf += line
        out.append(buf.strip())
        buf = ""
    # [#83] Only the shipped image: an earlier stage rebuilds ffmpeg and has its
    # own apt calls (tests/test_ffmpeg_fix.py).
    froms = [i for i, ins in enumerate(out) if ins.startswith("FROM ")]
    return out[froms[-1] :]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _replace(text: str, *pairs: tuple[str, str]) -> str:
    for old, new in pairs:
        assert old in text, f"fixture text not found: {old!r}"
        text = text.replace(old, new)
    return text


def _requirements_run(instructions: list[str]) -> str:
    for ins in instructions:
        if (
            ins.split()[0] == "RUN"
            and "requirements.txt" in ins
            and "pip install" in ins
        ):
            return ins
    raise AssertionError("no requirements RUN found")


def check_base(instructions):
    froms = [s for s in instructions if s.split()[0] == "FROM"]
    assert len(froms) == 1, (
        f"expected exactly one FROM in the shipped stage, got {froms}"
    )
    assert froms[0] == BASE, froms[0]


def check_venv(instructions):
    runs = [i for i, s in enumerate(instructions) if s.split()[0] == "RUN"]
    assert runs, "no RUN instruction"
    envs = [i for i, s in enumerate(instructions) if s == VENV_ENV]
    assert len(envs) == 1, f"expected exactly one `{VENV_ENV}`, got {len(envs)}"
    assert envs[0] < runs[0], "the venv PATH ENV must come before the first RUN"
    for ins in instructions:
        if ins.split()[0] == "ENV" and ins != VENV_ENV:
            assert not re.search(r"\sPATH[= ]", ins), f"a second ENV sets PATH: {ins}"
        assert "PIP_BREAK_SYSTEM_PACKAGES" not in ins, ins
        assert "--system-site-packages" not in ins, ins
    steps = [step.strip() for step in _requirements_run(instructions).split("&&")]
    venv = [i for i, step in enumerate(steps) if VENV_STEP in step]
    install = [i for i, step in enumerate(steps) if "pip install" in step]
    assert venv, f"the requirements RUN has no `{VENV_STEP}` step"
    assert install, "the requirements RUN has no pip install step"
    assert venv[0] < install[0], "the venv is not created before the pip install"
    for ins in instructions:
        assert "--break-system-packages" not in ins, ins


def check_pip_leaves_in_its_own_layer(instructions):
    run = _requirements_run(instructions)
    assert "||" not in run and ";" not in run, run
    steps = [step.strip() for step in run.split("&&")]
    assert len(steps) >= 3, steps
    assert "pip install" in steps[-3], steps[-3]
    assert steps[-2] == "python3 -m pip check", steps[-2]
    assert steps[-1] == "python3 -m pip uninstall -y pip", steps[-1]


def check_user(instructions):
    runs = [s for s in instructions if s.split()[0] == "RUN" and "apt-get install" in s]
    assert runs, "no RUN with apt-get install"
    run = runs[0]
    assert "||" not in run and ";" not in run, run
    assert run.endswith("&& userdel -r ubuntu"), run[-80:]


def check_cache_ids(instructions):
    apt_runs = [s for s in instructions if s.split()[0] == "RUN" and "apt-get" in s]
    assert len(apt_runs) == 2, f"expected two RUNs with apt-get, got {len(apt_runs)}"
    for run in apt_runs:
        for mount in APT_CACHE_MOUNTS:
            assert mount in run, f"{mount} missing from {run[:120]}"
    allowed = set(APT_CACHE_MOUNTS)
    for ins in instructions:
        for token in ins.split():
            if not token.startswith("--mount="):
                continue
            match = re.search(r"target=([^,]+)", token)
            if match and match.group(1).startswith("/var"):
                assert token in allowed, (
                    f"unexpected mount of a path under /var: {token}"
                )


def check_constraints(text):
    pins = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert len(pins) == 43, f"expected 43 pins, got {len(pins)}"
    assert "filelock==4.7.0" in pins, "filelock is not pinned to exactly 4.7.0"
    assert not any(re.match(r"exceptiongroup\b", pin) for pin in pins), (
        "exceptiongroup is still pinned"
    )


def check_exception_gone(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    assert lines, ".trivyignore.yaml is empty"
    assert lines[-1] == "vulnerabilities: []", lines[-1]
    assert "filelock" not in text, ".trivyignore.yaml still names filelock"
    assert "expired_at" not in text, ".trivyignore.yaml still carries an expiry"


def check_ci_python_version(pr_text, release_text):
    pr_lines = pr_text.splitlines(keepends=True)
    starts = [i for i, line in enumerate(pr_lines) if line.rstrip() == "  patches:"]
    ends = [i for i, line in enumerate(pr_lines) if line.rstrip() == "  build:"]
    assert starts and ends, "pr.yml has no `patches:` and `build:` jobs"
    part = "".join(pr_lines[starts[0] : ends[0]])
    for name, text in (("pr.yml patches job", part), ("release.yml", release_text)):
        assert 'python-version: "3.12"' in text, (
            f'{name} does not set python-version: "3.12"'
        )
        assert '"3.11"' not in text, f'{name} still mentions "3.11"'


def test_t1_the_base_image_is_ubuntu_24_04():
    text = _read(DOCKERFILE)
    check_base(_instructions(text))

    old_tag = _replace(text, ("runtime-ubuntu24.04", "runtime-ubuntu22.04"))
    with pytest.raises(AssertionError):
        check_base(_instructions(old_tag))

    # A third stage is refused in tests/test_ffmpeg_fix.py.


def test_t2_the_python_packages_live_in_a_venv():
    text = _read(DOCKERFILE)
    check_venv(_instructions(text))

    removed = _replace(text, (VENV_ENV, ""))
    with pytest.raises(AssertionError):
        check_venv(_instructions(removed))

    moved = _replace(
        text,
        (VENV_ENV, ""),
        (
            'CMD ["python3", "launcher.py"]',
            'CMD ["python3", "launcher.py"]\n' + VENV_ENV,
        ),
    )
    with pytest.raises(AssertionError):
        check_venv(_instructions(moved))

    plain = _replace(text, (VENV_STEP, "python3 -m venv /opt/venv"))
    with pytest.raises(AssertionError):
        check_venv(_instructions(plain))

    unguarded = _replace(
        text, ("-c /constraints.txt", "-c /constraints.txt --break-system-packages")
    )
    with pytest.raises(AssertionError):
        check_venv(_instructions(unguarded))


def test_t2_nothing_later_undoes_the_venv():
    text = _read(DOCKERFILE)
    last = 'CMD ["python3", "launcher.py"]'
    for extra in (
        "ENV PATH=/usr/bin:$PATH",
        "ENV PATH /usr/bin:$PATH",
        "ENV FOO=1 PATH=/usr/bin:$PATH",
        "ENV PIP_BREAK_SYSTEM_PACKAGES=1",
    ):
        with pytest.raises(AssertionError):
            check_venv(_instructions(_replace(text, (last, extra + "\n" + last))))
    shared = _replace(text, (VENV_STEP, VENV_STEP + " --system-site-packages"))
    with pytest.raises(AssertionError):
        check_venv(_instructions(shared))
    # other names that end in PATH stay allowed
    check_venv(_instructions(_replace(text, (last, "ENV MODEL_PATH=/x\n" + last))))


def test_t3_pip_leaves_in_its_own_layer():
    text = _read(DOCKERFILE)
    check_pip_leaves_in_its_own_layer(_instructions(text))

    no_uninstall = _replace(text, (" \\\n    && python3 -m pip uninstall -y pip", ""))
    with pytest.raises(AssertionError):
        check_pip_leaves_in_its_own_layer(_instructions(no_uninstall))

    tolerant = _replace(
        text, ("python3 -m pip check \\", "python3 -m pip check || true \\")
    )
    with pytest.raises(AssertionError):
        check_pip_leaves_in_its_own_layer(_instructions(tolerant))

    swapped = _replace(
        text,
        (
            "    && python3 -m pip check \\\n    && python3 -m pip uninstall -y pip",
            "    && python3 -m pip uninstall -y pip \\\n    && python3 -m pip check",
        ),
    )
    with pytest.raises(AssertionError):
        check_pip_leaves_in_its_own_layer(_instructions(swapped))


def test_t4_the_base_user_is_removed():
    text = _read(DOCKERFILE)
    check_user(_instructions(text))

    gone = _replace(text, (" \\\n    && userdel -r ubuntu", ""))
    with pytest.raises(AssertionError):
        check_user(_instructions(gone))

    ignored = _replace(text, ("&& userdel -r ubuntu", "&& userdel -r ubuntu || true"))
    with pytest.raises(AssertionError):
        check_user(_instructions(ignored))

    swallowed = _replace(text, ("&& userdel -r ubuntu", "&& userdel -r ubuntu; true"))
    with pytest.raises(AssertionError):
        check_user(_instructions(swallowed))


def test_t5_the_apt_cache_mounts_carry_noble_ids():
    text = _read(DOCKERFILE)
    check_cache_ids(_instructions(text))

    second_only = _replace(
        text,
        (
            APT_CACHE_MOUNTS[0]
            + " \\\n    "
            + APT_CACHE_MOUNTS[1]
            + ' \\\n    echo "apt-refresh=${APT_REFRESH}"',
            "--mount=type=cache,target=/var/cache/apt,sharing=locked"
            + " \\\n    "
            + APT_CACHE_MOUNTS[1]
            + ' \\\n    echo "apt-refresh=${APT_REFRESH}"',
        ),
    )
    with pytest.raises(AssertionError):
        check_cache_ids(_instructions(second_only))

    same_id = _replace(text, ("id=noble-apt-lib,target", "id=noble-apt-cache,target"))
    with pytest.raises(AssertionError):
        check_cache_ids(_instructions(same_id))


def test_t6_the_constraints_pin_filelock_4_7_0_and_43_pins():
    text = _read(CONSTRAINTS)
    check_constraints(text)

    old_filelock = _replace(text, ("filelock==4.7.0", "filelock==3.32.3"))
    with pytest.raises(AssertionError):
        check_constraints(old_filelock)

    with_exceptiongroup = _replace(
        text, ("fastapi==0.141.1\n", "exceptiongroup==1.3.1\nfastapi==0.141.1\n")
    )
    with pytest.raises(AssertionError):
        check_constraints(with_exceptiongroup)

    fewer = _replace(text, ("watchdog==6.0.0\n", ""))
    with pytest.raises(AssertionError):
        check_constraints(fewer)


def test_t7_the_filelock_exception_is_gone():
    assert TRIVYIGNORE.is_file(), ".trivyignore.yaml is missing"
    text = _read(TRIVYIGNORE)
    check_exception_gone(text)
    assert ".trivyignore.yaml" in _read(SECURITY), (
        "security.yml does not name .trivyignore.yaml"
    )

    named = _replace(
        text,
        ("vulnerabilities: []", "vulnerabilities:\n  - id: CVE-2026-112940 # filelock"),
    )
    with pytest.raises(AssertionError):
        check_exception_gone(named)

    expired = _replace(
        text, ("vulnerabilities: []", "expired_at: 2027-01-31\nvulnerabilities: []")
    )
    with pytest.raises(AssertionError):
        check_exception_gone(expired)


def test_t8_ci_uses_the_python_version_the_image_ships():
    pr_text = _read(PR)
    release_text = _read(RELEASE)
    check_ci_python_version(pr_text, release_text)

    old_pr = _replace(pr_text, ('python-version: "3.12"', 'python-version: "3.11"'))
    with pytest.raises(AssertionError):
        check_ci_python_version(old_pr, release_text)

    old_release = _replace(
        release_text, ('python-version: "3.12"', 'python-version: "3.11"')
    )
    with pytest.raises(AssertionError):
        check_ci_python_version(pr_text, old_release)
