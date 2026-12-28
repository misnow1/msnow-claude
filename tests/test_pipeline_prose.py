"""scripts/ste-lint and scripts/check-prose: the STE prose check and its exempt list.

Most tests use a stand-in for `curl` and a stand-in linter in the cache, so they need no network.
The tests with the `network` marker use the real pinned file. One test also holds the `unslop`
install command in the docs to the commit of the linter.
"""

import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from conftest import REPO_ROOT

SCRIPTS = REPO_ROOT / "template" / "scripts"
STE_LINT = SCRIPTS / "ste-lint"
CHECK_PROSE = SCRIPTS / "check-prose"
EXEMPT = ".prose-lint-exempt"
LINTER_PATH = "skills/unslop/scripts/ste-lint.py"


def pinned(name: str, pattern: str) -> str:
    """The value of a `NAME=` line of the script. Empty when the script has none."""
    text = STE_LINT.read_text() if STE_LINT.exists() else ""
    match = re.search(rf"^{name}=({pattern})$", text, re.MULTILINE)
    return match.group(1) if match else ""


COMMIT = pinned("COMMIT", "[0-9a-f]{40}")
SUM = pinned("SUM", "[0-9a-f]{64}")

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
# A stand-in for ste-lint.py. It prints its arguments and exits with 7.
ARGUMENT_LINTER = """import sys
print("linter stand-in:", *sys.argv[1:])
sys.exit(7)
"""
# A stand-in for ste-lint.py that reads the first word of the file that it gets. It copies the
# output layout and the exit statuses of the real linter.
WORD_LINTER = """import sys

word = open(sys.argv[-1]).read().split()[0]
if word == "pass":
    print("\\n0 findings (0 hard, baseline 0), 3 words, cap 25, 0.0 per 100 words")
elif word == "advisory":
    print("\\n1 findings (0 hard, baseline 0), 3 words, cap 25, 0.0 per 100 words")
elif word == "hard":
    print(sys.argv[-1] + ":1:1 semicolon: stand-in finding")
    print("\\n1 findings (1 hard, baseline 0), 3 words, cap 25, 0.0 per 100 words")
    sys.exit(1)
elif word == "crash":
    print("Traceback (most recent call last):")
    sys.exit(1)
else:
    sys.exit(int(word))
"""


def cache_file(root: Path) -> Path:
    return root / "cache" / f"ste-lint-{COMMIT}" / "ste-lint.py"


def seed_cache(root: Path, linter: str) -> None:
    file = cache_file(root)
    file.parent.mkdir(parents=True)
    file.write_text(linter)


def stub_bin(root: Path) -> Path:
    bin_dir = root / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "curl").write_text(CURL)
    (bin_dir / "curl").chmod(0o755)
    return bin_dir


def run(
    root: Path,
    script: Path,
    *args: str,
    env: dict[str, str] | None = None,
    bin_dir: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a script in `root`, with the cache in `root/cache` and the stand-ins first on PATH."""
    base = {k: v for k, v in os.environ.items() if k not in ("PRE_COMMIT_HOME", "XDG_CACHE_HOME")}
    if bin_dir:
        base["PATH"] = f"{bin_dir}{os.pathsep}{base['PATH']}"
    base["PRE_COMMIT_HOME"] = str(root / "cache")
    return subprocess.run(
        ["sh", str(script), *args],
        cwd=root,
        env={**base, **(env or {})},
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=300,
    )


def curl_calls(bin_dir: Path) -> list[str]:
    log = bin_dir / "curl.log"
    return log.read_text().splitlines() if log.exists() else []


def cached_files(root: Path) -> list[Path]:
    return [path for path in (root / "cache").rglob("*") if path.is_file()]


# scripts/ste-lint


def test_the_script_pins_a_commit_and_a_sum() -> None:
    assert COMMIT
    assert SUM


def test_the_unslop_install_command_pins_the_commit_of_the_linter() -> None:
    # The skill and the linter are one upstream repo, so a person installs the skill at the same
    # commit that the check runs.
    commands = []
    for doc in ["README.md", "template/CONTRIBUTING.md.jinja"]:
        text = (REPO_ROOT / doc).read_text()
        found = re.findall(r"^npx skills@.*andrew-skills.*$", text, re.MULTILINE)
        assert len(found) == 1, doc
        commands.append(found[0])

    assert commands[0] == commands[1]  # one CLI version and one set of flags
    assert f"andrewthetechie/andrew-skills@{COMMIT} " in commands[0]


def test_the_download_is_the_pinned_file_over_https(tmp_path: Path) -> None:
    bin_dir = stub_bin(tmp_path)

    run(tmp_path, STE_LINT, "--selftest", env={"PAYLOAD": "junk"}, bin_dir=bin_dir)

    (call,) = curl_calls(bin_dir)
    upstream = "https://raw.githubusercontent.com/andrewthetechie/andrew-skills"
    url = f"{upstream}/{COMMIT}/{LINTER_PATH}"
    assert url in call.split()
    assert "--proto =https" in call
    assert "--tlsv1.2" in call


def test_a_download_with_the_wrong_checksum_exits_3_and_leaves_no_file(tmp_path: Path) -> None:
    result = run(
        tmp_path, STE_LINT, "x.md", env={"PAYLOAD": "not the file"}, bin_dir=stub_bin(tmp_path)
    )

    assert result.returncode == 3
    assert "checksum mismatch" in result.stderr
    assert cached_files(tmp_path) == []


def test_a_failed_download_exits_3_and_leaves_no_file(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        STE_LINT,
        "x.md",
        env={"CURL_EXIT": "22", "PAYLOAD": ""},
        bin_dir=stub_bin(tmp_path),
    )

    assert result.returncode == 3
    assert "download" in result.stderr
    assert cached_files(tmp_path) == []


def test_a_machine_with_no_sha256_tool_exits_3_and_says_so(tmp_path: Path) -> None:
    bin_dir = stub_bin(tmp_path)
    # A PATH with the tools that the script needs before the sum, and neither sha256sum nor shasum.
    for tool in ("mktemp", "rm"):
        (bin_dir / tool).symlink_to(shutil.which(tool) or tool)

    result = subprocess.run(
        ["/bin/sh", str(STE_LINT), "x.md"],
        cwd=tmp_path,
        env={"PATH": str(bin_dir), "PRE_COMMIT_HOME": str(tmp_path / "cache"), "PAYLOAD": "junk"},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 3
    assert "no sha256sum or shasum" in result.stderr
    assert "checksum mismatch" not in result.stderr
    assert cached_files(tmp_path) == []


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
def test_a_cached_file_runs_with_the_arguments_and_no_download(
    tmp_path: Path, env: dict[str, str], folder: str
) -> None:
    bin_dir = stub_bin(tmp_path)
    cached = tmp_path / folder / f"ste-lint-{COMMIT}" / "ste-lint.py"
    cached.parent.mkdir(parents=True)
    cached.write_text(ARGUMENT_LINTER)

    result = run(
        tmp_path,
        STE_LINT,
        "--",
        "a b.md",
        env={key: value.format(root=tmp_path) for key, value in env.items()},
        bin_dir=bin_dir,
    )

    assert result.stdout == "linter stand-in: -- a b.md\n"
    assert result.returncode == 7  # the exit code of the linter reaches the caller
    assert curl_calls(bin_dir) == []


def test_the_linter_can_print_a_dash_when_the_locale_cannot(tmp_path: Path) -> None:
    """A rule prints the em dash that it finds. A crash there would exit 1, as a finding does."""
    seed_cache(tmp_path, 'print("dash: \\u2014")\n')

    result = run(tmp_path, STE_LINT, "x.md", env={"PYTHONIOENCODING": "ascii"})

    assert result.returncode == 0, result.stderr
    assert result.stdout == "dash: \u2014\n"


# scripts/check-prose, with a stand-in linter


@pytest.fixture
def project(tmp_path: Path) -> Iterator[Callable[..., Path]]:
    """Make a folder with the two scripts and a stand-in linter in the cache."""

    def make(**docs: str) -> Path:
        (tmp_path / "scripts").mkdir()
        for script in (STE_LINT, CHECK_PROSE):
            shutil.copy(script, tmp_path / "scripts" / script.name)
        seed_cache(tmp_path, WORD_LINTER)
        for name, text in docs.items():
            (tmp_path / f"{name}.md").write_text(text)
        return tmp_path

    yield make


def check(root: Path, *files: str) -> subprocess.CompletedProcess[str]:
    return run(root, root / "scripts" / "check-prose", *files)


def exempt(root: Path, text: str) -> None:
    (root / EXEMPT).write_text(text)


def test_a_file_with_no_hard_finding_passes(project: Callable[..., Path]) -> None:
    root = project(good="pass")

    assert check(root, "./good.md").returncode == 0


def test_a_file_with_only_advisory_findings_passes(project: Callable[..., Path]) -> None:
    root = project(soft="advisory")

    assert check(root, "./soft.md").returncode == 0


def test_a_file_with_a_hard_finding_fails_and_shows_the_linter_output(
    project: Callable[..., Path],
) -> None:
    root = project(bad="hard")

    result = check(root, "./bad.md")

    assert result.returncode == 1
    assert "./bad.md:1:1 semicolon: stand-in finding" in result.stdout


def test_the_check_runs_the_linter_on_each_file_and_reports_each_failure(
    project: Callable[..., Path],
) -> None:
    root = project(good="pass", bad="hard", worse="hard")

    result = check(root, "./good.md", "./bad.md", "./worse.md")

    assert result.returncode == 1
    assert "./bad.md:1:1" in result.stdout
    assert "./worse.md:1:1" in result.stdout


def test_a_file_that_is_not_there_is_skipped(project: Callable[..., Path]) -> None:
    root = project()

    assert check(root, "./gone.md").returncode == 0


def test_an_exempt_file_with_a_hard_finding_passes(project: Callable[..., Path]) -> None:
    root = project(old="hard")
    exempt(root, "old.md\n")

    result = check(root, "./old.md")

    assert result.returncode == 0
    assert "old.md: exempt, has hard findings" in result.stdout


def test_an_exempt_file_with_no_hard_finding_fails_and_says_how_to_fix_it(
    project: Callable[..., Path],
) -> None:
    root = project(old="pass", soft="advisory")
    exempt(root, "old.md\nsoft.md\n")

    result = check(root, "./old.md", "./soft.md")

    assert result.returncode == 1
    assert f"./old.md: no hard finding. Remove its line from {EXEMPT}" in result.stdout
    assert f"./soft.md: no hard finding. Remove its line from {EXEMPT}" in result.stdout


def test_a_listed_file_that_is_gone_fails(project: Callable[..., Path]) -> None:
    root = project(good="pass")
    exempt(root, "gone.md\n")

    result = check(root, "./good.md")

    assert result.returncode == 1
    assert f"gone.md: listed in {EXEMPT}, but the file does not exist" in result.stdout


def test_comments_blank_lines_spaces_and_a_leading_dot_slash_in_the_list_do_not_matter(
    project: Callable[..., Path],
) -> None:
    root = project(old="hard", older="hard")
    exempt(root, "# Old files.\n\n  ./old.md  \nolder.md\n")

    result = check(root, "old.md", "./older.md")

    assert result.returncode == 0, result.stdout


def test_a_name_that_is_part_of_an_exempt_name_is_not_exempt(project: Callable[..., Path]) -> None:
    root = project(old="hard", ol="hard")
    exempt(root, "old.md\n")

    result = check(root, "./ol.md")

    assert result.returncode == 1


def test_a_path_with_a_newline_fails_and_says_so(project: Callable[..., Path]) -> None:
    root = project()

    result = check(root, "a\nb.md")

    assert result.returncode == 1
    assert "the path has a newline" in result.stdout


@pytest.mark.parametrize("status", ["2", "3", "crash"])
@pytest.mark.parametrize("listed", [False, True])
def test_a_linter_that_fails_is_not_read_as_a_finding(
    project: Callable[..., Path], status: str, listed: bool
) -> None:
    """A crash exits 1 as well, so only the summary line of the linter marks a finding."""
    root = project(broken=status)
    if listed:
        exempt(root, "broken.md\n")

    result = check(root, "./broken.md")

    assert result.returncode == 1
    assert "./broken.md: the STE linter failed (status " in result.stdout
    assert "exempt, has hard findings" not in result.stdout


def test_a_crash_shows_the_linter_output(project: Callable[..., Path]) -> None:
    root = project(broken="crash")

    result = check(root, "./broken.md")

    assert "Traceback (most recent call last):" in result.stdout


def test_a_file_name_that_starts_with_a_dash_is_a_file(project: Callable[..., Path]) -> None:
    root = project(**{"-x": "hard"})

    result = check(root, "./-x.md")

    assert result.returncode == 1
    assert "./-x.md:1:1" in result.stdout


# The real pinned linter


@pytest.fixture(scope="module")
def real_cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A root with the real linter in its cache. The first test that needs it downloads it."""
    root = tmp_path_factory.mktemp("real")
    result = run(root, STE_LINT, "--selftest")
    assert result.returncode == 0, result.stderr + result.stdout
    return root


@pytest.mark.network
def test_the_real_download_is_the_pinned_file_and_the_second_run_needs_no_network(
    tmp_path: Path,
) -> None:
    first = run(tmp_path, STE_LINT, "--selftest")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "curl").write_text("#!/bin/sh\nexit 1\n")
    (bin_dir / "curl").chmod(0o755)

    second = run(tmp_path, STE_LINT, "--selftest", bin_dir=bin_dir)

    assert first.returncode == 0, first.stderr + first.stdout
    assert second.returncode == 0, second.stderr + second.stdout
    # The install leaves no temp file in the cache.
    assert [path.name for path in cached_files(tmp_path)] == ["ste-lint.py"]


@pytest.fixture
def real_project(tmp_path: Path, real_cache: Path) -> Path:
    for script in (STE_LINT, CHECK_PROSE):
        (tmp_path / "scripts").mkdir(exist_ok=True)
        shutil.copy(script, tmp_path / "scripts" / script.name)
    shutil.copytree(real_cache / "cache", tmp_path / "cache")
    return tmp_path


def long_sentence(words: int) -> str:
    return " ".join(["Use"] + ["it"] * (words - 1)) + ".\n"


@pytest.mark.network
@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Run it; then stop.\n", "semicolon"),
        (long_sentence(26), "long-sentence"),
        ("- Use the first item and\n- Use the second item\n", "dangling-conjunction"),
    ],
    ids=["semicolon", "long-sentence", "dangling-conjunction"],
)
def test_the_real_linter_fails_each_hard_rule_and_names_the_file_and_the_rule(
    real_project: Path, text: str, rule: str
) -> None:
    (real_project / "bad.md").write_text(text)

    result = check(real_project, "./bad.md")

    assert result.returncode == 1
    assert "./bad.md:1:" in result.stdout
    assert rule in result.stdout


@pytest.mark.network
def test_the_real_linter_passes_a_clean_doc_and_a_sentence_at_the_limit(
    real_project: Path,
) -> None:
    (real_project / "good.md").write_text("Run the tool.\n\n" + long_sentence(25))
    (real_project / "soft.md").write_text("The tool was run by the team.\n")

    assert check(real_project, "./good.md", "./soft.md").returncode == 0


@pytest.mark.network
def test_the_real_linter_cannot_read_a_file_that_is_not_utf8_and_that_is_a_failure(
    real_project: Path,
) -> None:
    (real_project / "bad.md").write_bytes(b"\xff\xfe bad\n")

    result = check(real_project, "./bad.md")

    assert result.returncode == 1
    assert "./bad.md: the STE linter failed (status 2)" in result.stdout
