"""A stand-in for `gh api` with state, for the tests of the settings script.

The stand-in acts like the real command where the script can see it:

- A failure prints the response body on stdout and `gh: <message> (HTTP n)` on stderr, and exits 1.
- `--paginate` together with `--input` fails, as it does in the real command.
- `--jq` runs the real `jq` on the response.
- Labels and rulesets that a POST creates stay in the state for the next call and the next run.
- The workflows of the template also call `gh pr list`, `gh pr merge` and `gh repo view`. The state
  holds what they print: `pr_list`, `default_branch` and `branch_rules`. It also holds `commits`
  and `pr_files`, by PR number. `pulls` holds the object of a pull request, and `files` holds the
  raw text of a file by path.
"""

import json
import os
import stat
import sys
from pathlib import Path
from typing import Any, NamedTuple

STUB = r"""#!PYTHON
import base64
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = HERE / "state.json"
LOG = HERE / "calls.jsonl"


def fail(status, message, payload=None):
    if payload is not None:
        print(json.dumps(payload))
    print(f"gh: {message} (HTTP {status})", file=sys.stderr)
    sys.exit(1)


def parse(argv):
    call = {"method": "GET", "path": None, "flags": [], "jq": None, "raw": False}
    it = iter(argv)
    for arg in it:
        if arg == "-X":
            call["method"] = next(it)
        elif arg == "--input":
            next(it)
            call["flags"].append("--input")
        elif arg == "-H":
            call["raw"] = call["raw"] or "raw" in next(it)
        elif arg == "--jq":
            call["jq"] = next(it)
            call["flags"].append("--jq")
        elif arg.startswith("-"):
            call["flags"].append(arg)
        else:
            call["path"] = arg
    return call


def handle(method, rest, data, state, raw=False):
    base = rest.split("?")[0]
    if base == "":
        if method == "PATCH":
            for key, value in data.items():
                if key not in state["ignore"]:
                    state["repo"][key] = value
        return state["repo"]
    if base == "labels" and method == "POST":
        if data["name"] in state["labels"]:
            fail(422, "Validation Failed", {"errors": [{"code": "already_exists"}]})
        state["labels"][data["name"]] = data
        return data
    if base.startswith("labels/") and method == "PATCH":
        name = base.split("/", 1)[1]
        if name not in state["labels"]:
            fail(404, "Not Found")
        state["labels"][name].update(data)
        return state["labels"][name]
    if base == "rulesets":
        if method == "GET":
            return [{"id": r["id"], "name": r["name"]} for r in state["rulesets"]]
        ruleset = {"id": state["next_id"], "name": data["name"], "body": data}
        state["next_id"] += 1
        state["rulesets"].append(ruleset)
        return ruleset
    if base.startswith("rules/branches/"):
        return state["branch_rules"]
    if base.startswith("pulls/") and base.count("/") == 1:
        return state["pulls"].get(base.split("/")[1], {})
    if base.startswith("contents/"):
        text = state["files"][base.split("/", 1)[1]]
        if raw:
            return {"raw": text}
        return {"content": base64.b64encode(text.encode()).decode(), "encoding": "base64"}
    if base.startswith("pulls/") and base.endswith("/files"):
        return state["pr_files"].get(base.split("/")[1], [])
    if base.startswith("pulls/") and base.endswith("/commits"):
        return state["commits"].get(base.split("/")[1], [])
    if base.startswith("rulesets/") and method == "PUT":
        for ruleset in state["rulesets"]:
            if ruleset["id"] == int(base.split("/", 1)[1]):
                ruleset["body"] = data
                return ruleset
        fail(404, "Not Found")
    return {}


argv = sys.argv[1:]
call = parse(argv)
call["body"] = sys.stdin.read() if "--input" in call["flags"] else None
with LOG.open("a") as log:
    log.write(json.dumps({**call, "argv": argv}) + "\n")
if argv[:1] == ["pr"] or argv[:2] == ["repo", "view"]:
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if argv[:2] == ["pr", "merge"]:
        number = next(a for a in argv[2:] if a.isdigit() or a.startswith("http"))
        if number in state.get("pr_fail", []):
            fail(1, "merge failed")
    elif argv[:2] == ["pr", "list"]:
        print(json.dumps(state.get("pr_list", [])))
    elif argv[:2] == ["repo", "view"]:
        text = json.dumps({"defaultBranchRef": {"name": state.get("default_branch", "main")}})
        if call["jq"]:
            text = subprocess.run(
                ["jq", "-r", call["jq"]], input=text, capture_output=True, text=True, check=True
            ).stdout
        print(text.rstrip("\n"))
    sys.exit(0)
if argv[:1] != ["api"] or call["path"] is None:
    fail(1, "this stand-in has only the commands api, pr and repo view")
if "--paginate" in call["flags"] and "--input" in call["flags"]:
    print("the `--paginate` option is not supported with `--input`", file=sys.stderr)
    sys.exit(1)
state = {
    "repo": {},
    "labels": {},
    "rulesets": [],
    "next_id": 1,
    "fail": {},
    "fail_when": [],
    "ignore": [],
    "pr_list": [],
    "pr_fail": [],
    "default_branch": "main",
    "branch_rules": [],
    "commits": {},
    "pr_files": {},
    "files": {},
    "pulls": {},
}
if STATE.exists():
    state.update(json.loads(STATE.read_text()))
data = json.loads(call["body"]) if call["body"] else None
failure = state["fail"].get(f"{call['method']} {call['path']}")
for item in state["fail_when"]:
    if (item["method"], item["path"], item["body"]) == (call["method"], call["path"], data):
        failure = item
if failure:
    fail(failure["status"], failure.get("message", "failed"), failure.get("payload"))
owner, name, *rest = call["path"].split("/")[1:]
result = handle(call["method"], "/".join(rest), data, state, call["raw"])
STATE.write_text(json.dumps(state))
if "raw" in result and set(result) == {"raw"}:
    sys.stdout.write(result["raw"])
    sys.exit(0)
text = json.dumps(result)
if call["jq"]:
    text = subprocess.run(
        ["jq", "-r", call["jq"]], input=text, capture_output=True, text=True, check=True
    ).stdout
print(text)
"""


class Call(NamedTuple):
    method: str
    path: str
    flags: list[str]
    body: Any  # the JSON body that went in on stdin, or None


class GhStub:
    """A folder with a `gh` stand-in. Put `env()` into the environment of a command."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()
        gh = root / "gh"
        gh.write_text(STUB.replace("PYTHON", sys.executable, 1))
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)

    def env(self) -> dict[str, str]:
        return {"PATH": f"{self.root}{os.pathsep}{os.environ['PATH']}"}

    def state(self) -> dict[str, Any]:
        path = self.root / "state.json"
        state: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {}
        return state

    def set_state(self, **values: Any) -> None:
        self._write({**self.state(), **values})

    def fail(
        self,
        method: str,
        path: str,
        status: int,
        message: str,
        payload: Any = None,
        when: Any = None,
    ) -> None:
        """Make a call fail with an HTTP status. `path` is the full path of the call.

        With `when`, only a call with that JSON body fails. Without it, each call to the path does.
        """
        failure = {"status": status, "message": message, "payload": payload}
        if when is None:
            self.set_state(fail={**self.state().get("fail", {}), f"{method} {path}": failure})
        else:
            item = {"method": method, "path": path, "body": when, **failure}
            self.set_state(fail_when=[*self.state().get("fail_when", []), item])

    def calls(self) -> list[Call]:
        log = self.root / "calls.jsonl"
        if not log.exists():
            return []
        entries = [json.loads(line) for line in log.read_text().splitlines()]
        return [
            Call(e["method"], e["path"], e["flags"], json.loads(e["body"]) if e["body"] else None)
            for e in entries
        ]

    def commands(self, *words: str) -> list[list[str]]:
        """The arguments of each call that starts with these words, for example `pr`, `merge`."""
        log = self.root / "calls.jsonl"
        entries = (
            [json.loads(line)["argv"] for line in log.read_text().splitlines()]
            if log.exists()
            else []
        )
        return [argv for argv in entries if argv[: len(words)] == list(words)]

    def writes(self) -> list[Call]:
        return [call for call in self.calls() if call.method != "GET"]

    def forget_calls(self) -> None:
        (self.root / "calls.jsonl").unlink(missing_ok=True)

    def _write(self, state: dict[str, Any]) -> None:
        (self.root / "state.json").write_text(json.dumps(state))
