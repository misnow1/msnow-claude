"""The status line, run as Claude Code runs it: JSON on stdin, one rendered line on stdout."""

import json
import os
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
from conftest import REPO_ROOT

SCRIPT = REPO_ROOT / "statusline" / "statusline.sh"
GREEN, YELLOW, RED = "32", "33", "31"
SGR = r"\x1b\[(\d+(?:;\d+)*)m"
# Each bash on this machine: macOS keeps bash 3.2 at /bin/bash, and the script must run on it.
BASHES = sorted(
    {os.path.realpath(p) for p in (shutil.which("bash"), "/bin/bash") if p and Path(p).exists()}
)
PANE_CACHE = "herdr-ctx-w1_p1"
# C0 and C1 controls (SGR codes removed first) and bidi overrides.
CONTROL = "[\x00-\x1f\x7f\u0080-\u009f\u202a-\u202e\u2066-\u2069]"


def payload(used: Any, cwd: Path, **fields: Any) -> str:
    data: dict[str, Any] = {
        "model": {"display_name": "Test Model"},
        "context_window": {"used_percentage": used},
        "cost": {"total_cost_usd": 12.5, "total_lines_added": 3, "total_lines_removed": 1},
        "workspace": {"current_dir": str(cwd)},
    }
    data.update(fields)
    return json.dumps(data)


def run(stdin: str, cwd: Path, bash: str = "bash", **extra: str) -> str:
    drop = ("HERDR_", "XDG_RUNTIME_DIR", "STATUSLINE_")
    env = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
    env["STATUSLINE_COMPACT"] = "1"
    env.update(extra)
    result = subprocess.run(
        [bash, str(SCRIPT)],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd,
        check=True,
        timeout=5,
    )
    assert result.stderr == ""
    return result.stdout


def render(used: Any, cwd: Path, bash: str = "bash", **extra: str) -> str:
    return run(payload(used, cwd), cwd, bash, **extra)


def plain(line: str) -> str:
    return re.sub(SGR, "", line)


def context_colors(line: str, shown: str) -> tuple[str, list[str]]:
    percent = re.search(rf"{SGR}{shown}%", line)
    assert percent is not None, repr(line)
    return percent.group(1), re.findall(rf"{SGR}█+", line)


@pytest.mark.parametrize("bash", BASHES)
@pytest.mark.parametrize(
    ("used", "color"),
    [(0, GREEN), (69, GREEN), (70, YELLOW), (89, YELLOW), (90, RED), (100, RED)],
)
def test_context_use_has_one_standard_color(
    tmp_path: Path, bash: str, used: int, color: str
) -> None:
    percent, blocks = context_colors(render(used, tmp_path, bash), str(used))

    assert percent == color
    if used > 0:
        assert blocks
    assert all(code == color for code in blocks)


@pytest.mark.parametrize("bash", BASHES)
@pytest.mark.parametrize(
    ("used", "shown", "color", "filled"),
    [(69.6, "70", YELLOW, 6), (-20, "0", GREEN, 0), (150, "100", RED, 8), (1e300, "100", RED, 8)],
)
def test_out_of_range_use_is_rounded_and_clamped(
    tmp_path: Path, bash: str, used: float, shown: str, color: str, filled: int
) -> None:
    line = render(used, tmp_path, bash)
    percent, _ = context_colors(line, shown)

    assert percent == color
    assert plain(line).count("█") == filled


@pytest.mark.parametrize("bash", BASHES)
@pytest.mark.parametrize("used", [None, "abc"])
def test_use_that_is_not_a_number_shows_the_empty_bar(tmp_path: Path, bash: str, used: Any) -> None:
    shown = plain(render(used, tmp_path, bash))

    assert "--%" in shown
    assert "█" not in shown


@pytest.mark.parametrize("bash", BASHES)
def test_a_field_of_the_wrong_type_keeps_the_rest_of_the_line(tmp_path: Path, bash: str) -> None:
    stdin = payload(50, tmp_path, model="x", cost="free")
    shown = plain(run(stdin, tmp_path, bash, STATUSLINE_COMPACT="0"))

    assert "50%" in shown
    assert "$0.00" in shown


@pytest.mark.parametrize("bash", BASHES)
def test_input_that_is_not_json_shows_the_empty_bar(tmp_path: Path, bash: str) -> None:
    assert "--%" in plain(run("not json", tmp_path, bash, STATUSLINE_COMPACT="0"))


@pytest.mark.parametrize("bash", BASHES)
def test_full_layout_has_twenty_cells_and_the_cost(tmp_path: Path, bash: str) -> None:
    shown = plain(render(42, tmp_path, bash, STATUSLINE_COMPACT="0"))

    assert shown.count("█") + shown.count("░") == 20
    assert "$12.50" in shown


@pytest.mark.parametrize("bash", BASHES)
def test_comma_locale_does_not_change_numbers(tmp_path: Path, bash: str) -> None:
    found = subprocess.run(["locale", "-a"], capture_output=True, text=True, check=False)
    if not any(name.lower() in ("de_de.utf8", "de_de.utf-8") for name in found.stdout.split()):
        pytest.fail("the de_DE.UTF-8 locale is missing; Dockerfile.test generates it")

    shown = plain(render(72.4, tmp_path, bash, LC_ALL="de_DE.UTF-8", STATUSLINE_COMPACT="0"))

    assert "72%" in shown
    assert "$12.50" in shown


def git_repo(parent: Path, name: str, branch: str) -> Path:
    repo = parent / name
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", branch, str(repo)], check=True)
    return repo


@pytest.mark.parametrize("bash", BASHES)
@pytest.mark.parametrize("ctype", ["C", "en_US.UTF-8"])
def test_control_characters_never_reach_the_terminal(tmp_path: Path, bash: str, ctype: str) -> None:
    repo = git_repo(tmp_path, "re\x1b[2Jpo\u009b", "br\u009b2J\u202ex")
    stdin = payload(42, repo, model={"display_name": "M\x1b[31mX\u009b31mY\u2066"})

    shown = plain(run(stdin, repo, bash, LC_ALL=ctype, STATUSLINE_COMPACT="0"))

    assert re.search(CONTROL, shown) is None
    assert "re[2Jpo" in shown
    assert "M[31mX31mY" in shown


@pytest.mark.parametrize("bash", BASHES)
def test_compact_branch_is_cut_on_a_character_boundary(tmp_path: Path, bash: str) -> None:
    repo = git_repo(tmp_path, "repo", "é" * 30)

    shown = run(payload(42, repo), repo, bash, LC_ALL="C")  # decoding fails on a cut character

    assert "é" * 23 + "…" in shown


@pytest.mark.parametrize("bash", BASHES)
def test_a_negative_zero_cost_shows_as_zero(tmp_path: Path, bash: str) -> None:
    stdin = payload(42, tmp_path, cost={"total_cost_usd": -0.0})

    assert "$0.00" in plain(run(stdin, tmp_path, bash, STATUSLINE_COMPACT="0"))


def fake_herdr(
    tmp_path: Path, exit_code: int = 0, sleep: int = 0, ignore_term: bool = False
) -> tuple[Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "herdr-calls"
    trap = "trap '' TERM\n" if ignore_term else ""
    herdr = bin_dir / "herdr"
    herdr.write_text(
        f'#!/bin/sh\n{trap}echo "$$ $*" >> "{calls}"\nsleep {sleep}\nexit {exit_code}\n'
    )
    herdr.chmod(0o755)
    return bin_dir, calls


def herdr_env(tmp_path: Path, bin_dir: Path, **extra: str) -> dict[str, str]:
    env = {
        "HERDR_ENV": "1",
        "HERDR_PANE_ID": "w1:p1",
        "HOME": str(tmp_path / "home"),
        "TMPDIR": str(tmp_path / "shared-tmp"),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
    }
    env.update(extra)
    return env


def render_in_herdr(tmp_path: Path, bash: str, bin_dir: Path, used: int, **extra: str) -> float:
    start = time.monotonic()
    render(used, tmp_path, bash, **herdr_env(tmp_path, bin_dir, **extra))
    return time.monotonic() - start


def poll(check: Any, seconds: float = 5) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def calls_of(path: Path) -> list[str]:
    return path.read_text().splitlines() if path.exists() else []


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.fixture(params=BASHES)
def herdr_bash(request: pytest.FixtureRequest) -> str:
    bash: str = request.param
    return bash


@pytest.fixture
def herdr_home(tmp_path: Path) -> Path:
    (tmp_path / "home").mkdir()
    (tmp_path / "shared-tmp").mkdir()
    return tmp_path / "home" / ".cache" / "statusline"


def settled(cache_dir: Path) -> bool:
    return not (cache_dir / f"{PANE_CACHE}.sending").exists()


def test_herdr_gets_the_tokens_once_and_the_cache_is_private(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, calls = fake_herdr(tmp_path)

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)
    poll(lambda: (herdr_home / PANE_CACHE).exists() and settled(herdr_home))
    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)

    assert settled(herdr_home)  # the second render started no send
    sent = calls_of(calls)
    assert len(sent) == 1
    assert "--token ctx=42" in sent[0]
    assert "--token ctx_pct=42%" in sent[0]
    assert stat.S_IMODE(herdr_home.stat().st_mode) == 0o700
    assert not list((tmp_path / "shared-tmp").glob("*herdr*"))
    assert not list(Path("/tmp").glob(f"*{PANE_CACHE}*"))


def test_an_open_cache_dir_is_made_private(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, _ = fake_herdr(tmp_path)
    herdr_home.mkdir(parents=True, mode=0o755)
    herdr_home.chmod(0o755)

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)

    assert stat.S_IMODE(herdr_home.stat().st_mode) == 0o700


def test_a_symlinked_cache_dir_is_not_used(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, calls = fake_herdr(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    herdr_home.parent.mkdir(parents=True)
    herdr_home.symlink_to(elsewhere)

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)
    time.sleep(0.3)

    assert list(elsewhere.iterdir()) == []
    assert calls_of(calls) == []


def test_the_cache_goes_under_xdg_runtime_dir_when_it_is_set(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, _ = fake_herdr(tmp_path)
    runtime = tmp_path / "runtime"
    runtime.mkdir(mode=0o700)

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42, XDG_RUNTIME_DIR=str(runtime))

    poll(lambda: (runtime / "statusline" / PANE_CACHE).exists())
    assert not herdr_home.exists()


def test_a_new_value_is_sent_again(tmp_path: Path, herdr_bash: str, herdr_home: Path) -> None:
    bin_dir, calls = fake_herdr(tmp_path)

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)
    poll(lambda: (herdr_home / PANE_CACHE).exists() and settled(herdr_home))
    render_in_herdr(tmp_path, herdr_bash, bin_dir, 43)

    poll(lambda: len(calls_of(calls)) == 2)
    assert "--token ctx=43" in calls_of(calls)[1]


def test_a_value_sent_half_a_ttl_ago_is_sent_again(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, calls = fake_herdr(tmp_path)
    herdr_home.mkdir(parents=True, mode=0o700)
    (herdr_home / PANE_CACHE).write_text(f"42 {int(time.time()) - 1801}\n")

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)

    poll(lambda: len(calls_of(calls)) == 1)


def test_a_send_marker_from_the_future_does_not_block_sends(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, calls = fake_herdr(tmp_path)
    marker = herdr_home / f"{PANE_CACHE}.sending"
    marker.mkdir(parents=True)
    (marker / "ts").write_text(f"{int(time.time()) + 3600}\n")

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)

    poll(lambda: len(calls_of(calls)) == 1)


@pytest.mark.parametrize("ts", [None, ""], ids=["no ts file", "empty ts file"])
def test_a_send_marker_that_has_no_time_yet_is_not_stale(
    tmp_path: Path, herdr_bash: str, herdr_home: Path, ts: str | None
) -> None:
    # The render that wins the lock makes the marker first and writes the time a moment later. A
    # second render that comes between the two steps must not take the lock.
    bin_dir, calls = fake_herdr(tmp_path)
    marker = herdr_home / f"{PANE_CACHE}.sending"
    marker.mkdir(parents=True)
    if ts is not None:
        (marker / "ts").write_text(ts)

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)
    time.sleep(0.5)

    assert calls_of(calls) == []


def test_a_send_marker_that_never_gets_a_time_is_stale_after_the_limit(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    # A render that stops between the two steps leaves a marker with no time. The pane must not
    # wait for it forever.
    bin_dir, calls = fake_herdr(tmp_path)
    marker = herdr_home / f"{PANE_CACHE}.sending"
    marker.mkdir(parents=True)
    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)
    time.sleep(0.3)
    assert calls_of(calls) == []

    # The first render gave the marker a time. Make it older than the limit and render again.
    assert abs(int((marker / "ts").read_text()) - time.time()) < 5
    (marker / "ts").write_text(f"{int(time.time()) - 100}\n")
    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)

    poll(lambda: len(calls_of(calls)) == 1)


def test_a_send_marker_one_second_ahead_is_not_stale(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    # Renders read the clock at slightly different times. A render that reads it just before a
    # new second can see a marker that the winner dated one second later.
    bin_dir, calls = fake_herdr(tmp_path)
    marker = herdr_home / f"{PANE_CACHE}.sending"
    marker.mkdir(parents=True)
    (marker / "ts").write_text(f"{int(time.time()) + 1}\n")

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)
    time.sleep(0.5)

    assert calls_of(calls) == []


@pytest.mark.parametrize("kind", ["file", "dangling symlink"])
def test_a_send_marker_that_is_not_a_directory_is_replaced(
    tmp_path: Path, herdr_bash: str, herdr_home: Path, kind: str
) -> None:
    # Nothing in the script makes such a marker. If one exists, the pane must still recover.
    bin_dir, calls = fake_herdr(tmp_path)
    herdr_home.mkdir(parents=True, mode=0o700)
    marker = herdr_home / f"{PANE_CACHE}.sending"
    if kind == "file":
        marker.write_text("not a directory\n")
    else:
        marker.symlink_to(tmp_path / "nowhere")

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)

    poll(lambda: len(calls_of(calls)) == 1)


def test_a_failed_herdr_call_is_sent_again(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, calls = fake_herdr(tmp_path, exit_code=1)

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)
    poll(lambda: len(calls_of(calls)) == 1 and settled(herdr_home))
    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42)

    poll(lambda: len(calls_of(calls)) == 2)
    assert not (herdr_home / PANE_CACHE).exists()


def test_a_hung_herdr_neither_blocks_the_line_nor_piles_up(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, calls = fake_herdr(tmp_path, sleep=30)

    took = [render_in_herdr(tmp_path, herdr_bash, bin_dir, 40 + n) for n in range(4)]
    poll(lambda: len(calls_of(calls)) >= 1)
    time.sleep(0.3)

    assert max(took) < 2
    assert len(calls_of(calls)) == 1


def test_renders_at_the_same_time_start_one_send(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, calls = fake_herdr(tmp_path, sleep=2)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HERDR_", "XDG_RUNTIME"))}
    env.update(herdr_env(tmp_path, bin_dir, STATUSLINE_COMPACT="1"))

    procs = [
        subprocess.Popen(
            [herdr_bash, str(SCRIPT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            env=env,
            cwd=tmp_path,
        )
        for _ in range(6)
    ]
    for proc in procs:
        assert proc.stdin is not None
        proc.stdin.write(payload(42, tmp_path).encode())
        proc.stdin.close()
    for proc in procs:
        proc.wait(timeout=5)
    poll(lambda: len(calls_of(calls)) >= 1)
    time.sleep(0.5)

    assert len(calls_of(calls)) == 1


def test_a_send_that_ignores_term_is_killed(
    tmp_path: Path, herdr_bash: str, herdr_home: Path
) -> None:
    bin_dir, calls = fake_herdr(tmp_path, sleep=30, ignore_term=True)

    render_in_herdr(tmp_path, herdr_bash, bin_dir, 42, STATUSLINE_HERDR_TIMEOUT="1")
    poll(lambda: len(calls_of(calls)) == 1)
    pid = int(calls_of(calls)[0].split()[0])

    poll(lambda: not alive(pid), seconds=6)
    poll(lambda: settled(herdr_home))
