"""Process-boundary fakes for the Stop-time model rules: no Keychain, no 1Password, no model, no network.

The fakes record what they were called with, so a test can state the exact argv and the environment that crossed the
boundary. The token and Environment ID are made up and appear nowhere outside these tests.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from tests.runtime import StubWriter

FAKE_TOKEN = "ops_FAKE_TOKEN_FOR_TESTS_ONLY"
ENVIRONMENT_ID = "abcdefghijklmnopqrstuvwxyz"
CONTROL_POINTER = ".fake-control"

# Each fake reads where its control files are from CONTROL_POINTER beside it, so every test runs the same fake text.
LOCATE = """
import os
CONTROL = open(os.path.join(os.path.dirname(sys.argv[0]), @POINTER@)).read()
def control(name):
    return os.path.join(CONTROL, name)
"""

SECURITY = """
import json, sys
@LOCATE@
service = sys.argv[sys.argv.index("-s") + 1]
with open(control("calls.jsonl"), "a") as stream:
    stream.write(json.dumps({"program": "security", "argv": sys.argv[1:]}) + "\\n")
items = json.load(open(control("keychain.json")))
if service not in items:
    sys.exit(44)
print(items[service])
"""

OP = """
import json, os, sys
@LOCATE@
with open(control("calls.jsonl"), "a") as stream:
    stream.write(json.dumps({
        "program": "op",
        "argv": sys.argv[1:],
        "env_names": sorted(os.environ),
        "path": os.environ.get("PATH"),
        "has_token": os.environ.get("OP_SERVICE_ACCOUNT_TOKEN") == @TOKEN@,
    }) + "\\n")
child = sys.argv[sys.argv.index("--") + 1:]
os.execvp(child[0], child)
"""

JEV_LINT = """
import json, os, sys
@LOCATE@
dry_run = "--dry-run" in sys.argv
with open(control("calls.jsonl"), "a") as stream:
    stream.write(json.dumps({
        "program": "jev-lint",
        "argv": sys.argv[1:],
        "cwd": os.getcwd(),
        "literal_pathspecs": os.environ.get("GIT_LITERAL_PATHSPECS"),
        "env_names": sorted(os.environ),
        "path": os.environ.get("PATH"),
        "has_token": os.environ.get("OP_SERVICE_ACCOUNT_TOKEN") == @TOKEN@,
    }) + "\\n")
behavior = json.load(open(control("behavior.json")))
if dry_run:
    paths = ",".join(sys.argv[sys.argv.index("-c") + 2:])
    plans = json.load(open(control("plans.json")))
    print(json.dumps(plans[paths]) if paths in plans else open(control("plan.json")).read())
    sys.exit(0)
print(@TOKEN@, file=sys.stderr)
print(open(control("report.json")).read())
sys.exit(behavior.get("exit", 0))
"""

# Stands in for /usr/bin/timeout: it ends its command at the limit and exits 124, as the real one does.
# `status` makes it end at once the way a real one can: a positive value is an exit status, a negative one a signal.
# `timeout_status` ends the model run and `plan_timeout_status` the planning dry runs, so each stage is tested alone.
TIMEOUT = """
import json, os, subprocess, sys
@LOCATE@
with open(control("calls.jsonl"), "a") as stream:
    stream.write(json.dumps({"program": "timeout", "argv": sys.argv[1:]}) + "\\n")
stage = "plan_timeout_status" if "--dry-run" in sys.argv else "timeout_status"
status = json.load(open(control("behavior.json"))).get(stage)
if status is not None and status < 0:
    os.kill(os.getpid(), -status)
if status is not None:
    sys.exit(status)
arguments = sys.argv[1:]
while arguments[0].startswith("-"):
    option = arguments.pop(0)
    if option in ("-s", "-k"):
        arguments.pop(0)
limit = float(arguments.pop(0))
process = subprocess.Popen(arguments)
try:
    sys.exit(process.wait(timeout=limit))
except subprocess.TimeoutExpired:
    process.kill()
    process.wait()
    sys.exit(124)
"""


@dataclass(frozen=True, slots=True)
class Tools:
    """Fake `security`, `op` and `jev-lint` on PATH, a fake `timeout` at an absolute path, and their control files."""

    directory: Path
    timeout: Path

    @property
    def calls_file(self) -> Path:
        return self.directory / "calls.jsonl"

    def calls(self, program: str | None = None) -> list[dict]:
        """Every recorded invocation, optionally of one program, in order."""
        if not self.calls_file.exists():
            return []
        records = [json.loads(line) for line in self.calls_file.read_text().splitlines()]
        return [record for record in records if program in (None, record["program"])]

    def keychain(self, **items: str) -> None:
        """Replace the Keychain contents; a missing service makes the fake `security` fail."""
        (self.directory / "keychain.json").write_text(json.dumps(items))

    def plan(self, subjects: int, batches: list[tuple[str, int]] | None = None, cached: int = 0) -> None:
        """What `jev-lint review --dry-run --json` prints."""
        report = {
            "dryRun": True,
            "subjects": subjects,
            "cached": cached,
            "batches": [{"file": file, "subjects": count, "arm": "local"} for file, count in batches or []],
        }
        (self.directory / "plan.json").write_text(json.dumps(report))

    def write_plan_of_files(self, files: tuple[str, ...], subjects: int, cached: object) -> None:
        """What the dry run prints when it is asked about exactly `files`, instead of the plan for the whole diff."""
        plans_file = self.directory / "plans.json"
        plans = json.loads(plans_file.read_text())
        plans[",".join(files)] = {"dryRun": True, "subjects": subjects, "cached": cached, "batches": []}
        plans_file.write_text(json.dumps(plans))

    def write_report(self, findings: list[dict] | None = None, **extra: object) -> None:
        """What `jev-lint review --json` prints."""
        report = {
            "findings": findings or [],
            "spent": {"calls": 2, "inputTokens": 900, "usd": 0.0011, "ms": 3200},
            **extra,
        }
        (self.directory / "report.json").write_text(json.dumps(report))

    def raw_report(self, text: str) -> None:
        (self.directory / "report.json").write_text(text)

    def behave(self, **behavior: object) -> None:
        """Make the fake `jev-lint` exit with a status, or the fake `timeout` end at once with `timeout_status`."""
        (self.directory / "behavior.json").write_text(json.dumps(behavior))


def finding(rule: str = "command-query-naming", file: str = "notes.txt", line: int = 3) -> dict:
    return {
        "rule": rule,
        "file": file,
        "line": line,
        "reported": True,
        "value": 0.71,
        "at": 0.5,
        "message": f"{rule}: the name promises a query but the body writes",
    }


def _fill(template: str, values: dict[str, str]) -> str:
    for placeholder, value in values.items():
        template = template.replace(placeholder, value)
    return template


def install_tools(executable: StubWriter, directory: Path) -> Tools:
    """Write the four fakes and give them a healthy default: a one-subject plan, one finding."""
    directory.mkdir(exist_ok=True)
    values = {"@LOCATE@": LOCATE.replace("@POINTER@", repr(CONTROL_POINTER)), "@TOKEN@": repr(FAKE_TOKEN)}
    for name, template in (("security", SECURITY), ("op", OP), ("jev-lint", JEV_LINT)):
        executable(name, _fill(template, values))
    tools = Tools(directory, executable("timeout", _fill(TIMEOUT, values)))
    (tools.timeout.parent / CONTROL_POINTER).write_text(str(directory))
    tools.keychain(
        **{
            "agent-model-rules-op-token": FAKE_TOKEN,
            "agent-model-rules-op-environment": ENVIRONMENT_ID,
        }
    )
    (directory / "plans.json").write_text("{}")
    tools.plan(1, [("notes.txt", 1)])
    tools.write_report([finding()])
    tools.behave()
    return tools
