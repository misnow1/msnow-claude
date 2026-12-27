"""scripts/lychee: run a pinned lychee binary after a checksum check.

Most tests use stand-ins for `curl` and `uname`, so they need no network. The two tests with the
`network` marker download the real release, to prove that each pinned checksum is right.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import REPO_ROOT

SCRIPT = REPO_ROOT / "template" / "scripts" / "lychee"
RELEASE = "https://github.com/lycheeverse/lychee/releases/download/lychee-v0.24.2"
# The build of the release for each (uname -s, uname -m). The names come from the release page.
PLATFORMS = {
    ("Linux", "x86_64"): "x86_64-unknown-linux-musl",
    ("Linux", "aarch64"): "aarch64-unknown-linux-musl",
    ("Darwin", "arm64"): "aarch64-apple-darwin",
    ("Darwin", "x86_64"): "x86_64-apple-darwin",
}

UNAME = """#!/bin/sh
case "$1" in
    -s) echo {system} ;;
    -m) echo {machine} ;;
    *) exit 1 ;;
esac
"""
# A stand-in for curl. It logs its arguments, writes PAYLOAD to the file after -o, and exits with
# CURL_EXIT.
CURL = """#!/bin/sh
echo "$*" >> "$0.log"
prev=
for arg; do
    [ "$prev" = -o ] && printf '%s' "$PAYLOAD" > "$arg"
    prev=$arg
done
exit "${CURL_EXIT:-0}"
"""
# A stand-in for the lychee binary. It prints its arguments and exits with 7.
BINARY = """#!/bin/sh
echo "lychee stand-in: $*"
exit 7
"""


def stub_bin(root: Path, system: str, machine: str, real_curl: bool = False) -> Path:
    """A folder with a uname stand-in, and a curl stand-in unless the real curl is wanted."""
    bin_dir = root / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "uname").write_text(UNAME.format(system=system, machine=machine))
    (bin_dir / "uname").chmod(0o755)
    if not real_curl:
        (bin_dir / "curl").write_text(CURL)
        (bin_dir / "curl").chmod(0o755)
    return bin_dir


def run(
    bin_dir: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the script with the stand-ins first on PATH. The cache is in a folder of the test."""
    base = {k: v for k, v in os.environ.items() if k not in ("PRE_COMMIT_HOME", "XDG_CACHE_HOME")}
    base["PATH"] = f"{bin_dir}{os.pathsep}{base['PATH']}"
    base["PRE_COMMIT_HOME"] = str(bin_dir.parent / "cache")
    return subprocess.run(
        ["sh", str(SCRIPT), *args],
        cwd=bin_dir.parent,
        env={**base, **(env or {})},
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )


def cached_binaries(root: Path) -> list[Path]:
    return [path for path in root.rglob("lychee") if path.is_file()]


def curl_calls(bin_dir: Path) -> list[str]:
    log = bin_dir / "curl.log"
    return log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize(("system", "machine"), list(PLATFORMS))
def test_each_platform_asks_for_its_own_release_build_over_https(
    tmp_path: Path, system: str, machine: str
) -> None:
    bin_dir = stub_bin(tmp_path, system, machine)

    run(bin_dir, "--version", env={"PAYLOAD": "junk"})

    (call,) = curl_calls(bin_dir)
    assert f"{RELEASE}/lychee-{PLATFORMS[system, machine]}.tar.gz" in call.split()
    assert "--proto =https" in call
    assert "--tlsv1.2" in call


def test_a_download_with_the_wrong_checksum_fails_and_leaves_no_binary(tmp_path: Path) -> None:
    bin_dir = stub_bin(tmp_path, "Linux", "x86_64")

    result = run(bin_dir, "--version", env={"PAYLOAD": "not the release"})

    assert result.returncode == 1
    assert "checksum mismatch" in result.stderr
    assert cached_binaries(tmp_path / "cache") == []


def test_a_failed_download_fails_and_leaves_no_binary(tmp_path: Path) -> None:
    bin_dir = stub_bin(tmp_path, "Linux", "x86_64")

    result = run(bin_dir, "--version", env={"CURL_EXIT": "22", "PAYLOAD": ""})

    assert result.returncode == 1
    assert "download" in result.stderr
    assert cached_binaries(tmp_path / "cache") == []


def test_a_platform_with_no_pinned_build_fails_before_any_download(tmp_path: Path) -> None:
    bin_dir = stub_bin(tmp_path, "Linux", "riscv64")

    result = run(bin_dir, "--version")

    assert result.returncode == 1
    assert "no pinned lychee build for Linux riscv64" in result.stderr
    assert curl_calls(bin_dir) == []


def test_a_machine_with_no_sha256_tool_fails_and_says_so(tmp_path: Path) -> None:
    bin_dir = stub_bin(tmp_path, "Linux", "x86_64")
    # A PATH with the tools that the script needs before the sum, and neither sha256sum nor shasum.
    for tool in ("mktemp", "rm"):
        (bin_dir / tool).symlink_to(shutil.which(tool) or tool)

    result = subprocess.run(
        ["/bin/sh", str(SCRIPT), "--version"],
        cwd=tmp_path,
        env={"PATH": str(bin_dir), "PRE_COMMIT_HOME": str(tmp_path / "cache"), "PAYLOAD": "junk"},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 1
    assert "no sha256sum or shasum" in result.stderr
    assert "checksum mismatch" not in result.stderr
    assert cached_binaries(tmp_path / "cache") == []


@pytest.mark.parametrize(
    ("env", "folder"),
    [
        ({"PRE_COMMIT_HOME": "{root}/pc"}, "pc"),
        ({"PRE_COMMIT_HOME": "", "XDG_CACHE_HOME": "{root}/xdg"}, "xdg/pre-commit"),
        (
            {"PRE_COMMIT_HOME": "", "XDG_CACHE_HOME": "", "HOME": "{root}/home"},
            "home/.cache/pre-commit",
        ),
    ],
    ids=["PRE_COMMIT_HOME", "XDG_CACHE_HOME", "HOME"],
)
def test_a_cached_binary_runs_with_the_arguments_and_no_download(
    tmp_path: Path, env: dict[str, str], folder: str
) -> None:
    bin_dir = stub_bin(tmp_path, "Linux", "x86_64")
    binary = tmp_path / folder / "lychee-0.24.2" / "x86_64-unknown-linux-musl" / "lychee"
    binary.parent.mkdir(parents=True)
    binary.write_text(BINARY)
    binary.chmod(0o755)

    result = run(
        bin_dir,
        "--offline",
        "a b.md",
        env={key: value.format(root=tmp_path) for key, value in env.items()},
    )

    assert result.stdout == "lychee stand-in: --offline a b.md\n"
    assert result.returncode == 7  # the exit code of lychee reaches the caller
    assert curl_calls(bin_dir) == []


@pytest.mark.network
@pytest.mark.parametrize(("system", "machine"), list(PLATFORMS))
def test_the_pinned_checksum_of_each_platform_matches_the_real_release(
    tmp_path: Path, system: str, machine: str
) -> None:
    bin_dir = stub_bin(tmp_path, system, machine, real_curl=True)

    result = run(bin_dir, "--version")

    # A build of another platform cannot run here, so only the checksum step is under test.
    assert "checksum mismatch" not in result.stderr, result.stderr
    (binary,) = cached_binaries(tmp_path / "cache")
    assert binary.parent.name == PLATFORMS[system, machine]


@pytest.mark.network
def test_the_real_download_runs_lychee_and_the_second_run_needs_no_network(
    tmp_path: Path,
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    first = run(bin_dir, "--version")
    (bin_dir / "curl").write_text("#!/bin/sh\nexit 1\n")
    (bin_dir / "curl").chmod(0o755)

    second = run(bin_dir, "--version")

    assert first.stdout.strip() == "lychee 0.24.2", first.stderr
    assert second.stdout.strip() == "lychee 0.24.2", second.stderr
    # The install leaves no temp file in the cache.
    cache = tmp_path / "cache"
    assert [path.name for path in cache.rglob("*") if path.is_file()] == ["lychee"]
