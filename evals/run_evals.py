"""Run the python-dev-toolkit skill evals in evals/evals.json with a small model, by hand.

Each eval is a realistic request for one skill, a fixture folder to run it in, and the behaviours a
good run shows. This script prepares a scratch copy of the fixture, runs Claude Code on the request
in print mode (with the plugin loaded, or without it as a baseline), keeps the transcript, and writes
a grading sheet: whether the skill loaded and what each run cost are filled in from the transcript,
and the expected behaviours are boxes for a person to tick after reading it.

Model calls cost money, so nothing is called unless `run` gets --confirm-paid-run; every run is
capped with Claude Code's --max-budget-usd. `list`, `prepare` and `command` never call a model.

Usage (standard library only, Python 3.12+), from the repository root:

    python3 evals/run_evals.py list
    python3 evals/run_evals.py command 1             # print the claude command for eval 1
    python3 evals/run_evals.py prepare 1 --dest /tmp/eval-1
    python3 evals/run_evals.py run 1 2 3 --confirm-paid-run --out evals/results
    python3 evals/run_evals.py run all --baseline --confirm-paid-run --out evals/results

Checked with Claude Code 2.1.355 (`claude -p`, `--plugin-dir`, `--max-budget-usd`,
`--output-format stream-json`).
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent
PLUGIN = EVALS_DIR.parent  # the repository root is the python-dev-toolkit plugin folder
EVALS_FILE = EVALS_DIR / "evals.json"
FIXTURES = EVALS_DIR / "fixtures"

DEFAULT_MODEL = "haiku"
DEFAULT_BUDGET_USD = 0.50

# What a run may do without a person there to approve it. File edits are allowed inside the scratch
# folder (acceptEdits); shell commands only for the tools these skills use. Installers (brew, curl,
# npm, the PowerShell script) are left out on purpose: an eval never installs software on the machine
# that runs it, so a run that needs bd reports that it is missing.
ALLOWED_TOOLS = (
    "Read",
    "Glob",
    "Grep",
    "Edit",
    "Write",
    "Skill",
    "Bash(uv:*)",
    "Bash(uvx:*)",
    "Bash(python3:*)",
    "Bash(bd:*)",
    "Bash(git:*)",
    "Bash(ls:*)",
    "Bash(cat:*)",
    "Bash(rg:*)",
    "Bash(grep:*)",
    "Bash(which:*)",
)


@dataclass(frozen=True)
class Eval:
    id: int
    name: str
    skill: str
    fixture: str
    prompt: str
    expected_output: tuple[str, ...]
    git: bool = False


@dataclass
class RunFacts:
    """What the transcript shows, without a person reading it."""

    skills_loaded: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    cost_usd: float | None = None
    result: str = ""
    is_error: bool = False


def load_evals(path: Path = EVALS_FILE) -> list[Eval]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Eval(
            id=item["id"],
            name=item["name"],
            skill=item["skill"],
            fixture=item["fixture"],
            prompt=item["prompt"],
            expected_output=tuple(item["expected_output"]),
            git=bool(item.get("git", False)),
        )
        for item in data["evals"]
    ]


def select(evals: list[Eval], ids: list[str]) -> list[Eval]:
    """The evals named by id, or every eval for `all`. An unknown id is an error."""
    if ids == ["all"]:
        return evals
    by_id = {str(e.id): e for e in evals}
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        raise SystemExit(f"unknown eval id(s): {', '.join(unknown)} (see: list)")
    return [by_id[i] for i in ids]


def prepare(item: Eval, dest: Path) -> Path:
    """Copy the eval's fixture into `dest` (which must not exist yet); git-initialise it if asked."""
    source = FIXTURES / item.fixture
    if not source.is_dir():
        raise SystemExit(f"eval {item.id}: no fixture folder {source}")
    if dest.exists():
        raise SystemExit(f"{dest} already exists; give a new folder")
    shutil.copytree(source, dest)
    if item.git:
        for args in (
            ["git", "init", "-q"],
            ["git", "add", "-A"],
            [
                "git",
                "-c",
                "user.name=eval",
                "-c",
                "user.email=eval@example.invalid",
                "commit",
                "-q",
                "-m",
                "Fixture",
            ],
        ):
            subprocess.run(args, cwd=dest, check=True)
    return dest


def command(item: Eval, *, baseline: bool, model: str, budget_usd: float) -> list[str]:
    """The `claude -p` command for one run. The baseline leaves the plugin out."""
    args = [
        "claude",
        "-p",
        item.prompt,
        "--model",
        model,
        "--output-format",
        "stream-json",
        "--verbose",
        "--max-budget-usd",
        f"{budget_usd:.2f}",
        "--no-session-persistence",
        "--permission-mode",
        "acceptEdits",
        "--allowedTools",
        ",".join(ALLOWED_TOOLS),
    ]
    if not baseline:
        args += ["--plugin-dir", str(PLUGIN)]
    return args


def read_transcript(lines: list[str]) -> RunFacts:
    """Pull the skills loaded, the shell commands, the cost and the final text from stream-json."""
    facts = RunFacts()
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                tool_input = block.get("input") or {}
                if block.get("name") == "Skill" and "skill" in tool_input:
                    facts.skills_loaded.append(str(tool_input["skill"]))
                elif block.get("name") == "Bash" and "command" in tool_input:
                    facts.commands.append(str(tool_input["command"]))
        elif event.get("type") == "result":
            cost = event.get("total_cost_usd")
            facts.cost_usd = float(cost) if isinstance(cost, int | float) else None
            facts.result = str(event.get("result", ""))
            facts.is_error = bool(event.get("is_error", False))
    return facts


def skill_loaded(facts: RunFacts, skill: str) -> bool:
    """True when the run loaded the eval's skill, plain or namespaced (python-dev-toolkit:<skill>)."""
    return any(s == skill or s.endswith(f":{skill}") for s in facts.skills_loaded)


def sheet(item: Eval, facts: RunFacts, *, baseline: bool, model: str) -> str:
    """A grading sheet in Markdown: the facts the transcript shows, then boxes to tick by hand."""
    kind = "baseline, without the plugin" if baseline else "with the plugin"
    cost = "unknown" if facts.cost_usd is None else f"${facts.cost_usd:.4f}"
    loaded = "yes" if skill_loaded(facts, item.skill) else "no"
    lines = [
        f"# Eval {item.id}: {item.name} ({kind})",
        "",
        f"- **Skill:** `{item.skill}`, loaded: **{loaded}**"
        + (
            ""
            if not facts.skills_loaded
            else f" (all loaded: {', '.join(facts.skills_loaded)})"
        ),
        f"- **Model:** {model}",
        f"- **Cost:** {cost}",
        f"- **Ended in an error:** {'yes' if facts.is_error else 'no'}",
        f"- **Prompt:** {item.prompt}",
        "",
        "## Expected behaviours (tick after reading transcript.jsonl)",
        "",
        *[f"- [ ] {behaviour}" for behaviour in item.expected_output],
        "",
        "## Shell commands the run used",
        "",
        *([f"- `{c}`" for c in facts.commands] or ["- none"]),
        "",
        "## Final message",
        "",
        facts.result or "(none)",
        "",
    ]
    return "\n".join(lines)


def run_one(
    item: Eval, *, baseline: bool, model: str, budget_usd: float, out: Path
) -> tuple[Path, RunFacts]:
    """Run one eval in a scratch copy of its fixture; keep the transcript and the sheet in `out`."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder = (
        out
        / f"{item.id:02d}-{item.name}-{'baseline' if baseline else 'plugin'}-{stamp}"
    )
    folder.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix=f"eval-{item.id}-") as scratch:
        workspace = prepare(item, Path(scratch) / item.fixture)
        completed = subprocess.run(
            command(item, baseline=baseline, model=model, budget_usd=budget_usd),
            cwd=workspace,
            capture_output=True,
            text=True,
            check=False,
        )
    (folder / "transcript.jsonl").write_text(completed.stdout, encoding="utf-8")
    if completed.stderr:
        (folder / "stderr.txt").write_text(completed.stderr, encoding="utf-8")
    facts = read_transcript(completed.stdout.splitlines())
    (folder / "sheet.md").write_text(
        sheet(item, facts, baseline=baseline, model=model), encoding="utf-8"
    )
    return folder, facts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("list", help="list the evals")

    p_prepare = sub.add_parser(
        "prepare", help="copy one eval's fixture into a new folder"
    )
    p_prepare.add_argument("id")
    p_prepare.add_argument("--dest", type=Path, required=True)

    for name, help_text in (
        ("command", "print the claude command for evals, without running it"),
        ("run", "run evals with a model (costs money; needs --confirm-paid-run)"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("ids", nargs="+", help="eval ids, or: all")
        p.add_argument("--baseline", action="store_true", help="leave the plugin out")
        p.add_argument("--model", default=DEFAULT_MODEL)
        p.add_argument("--budget-usd", type=float, default=DEFAULT_BUDGET_USD)
        if name == "run":
            p.add_argument("--out", type=Path, default=EVALS_DIR / "results")
            p.add_argument(
                "--confirm-paid-run",
                action="store_true",
                help="required: each run calls the model and costs up to --budget-usd",
            )

    args = parser.parse_args(argv)
    evals = load_evals()

    if args.action == "list":
        for item in evals:
            print(f"{item.id:>2}  {item.skill:<22} {item.name}")
        return 0
    if args.action == "prepare":
        (item,) = select(evals, [args.id])
        print(prepare(item, args.dest))
        return 0

    chosen = select(evals, args.ids)
    if args.action == "command":
        for item in chosen:
            print(f"# eval {item.id}: run in a copy of evals/fixtures/{item.fixture}")
            print(
                shlex.join(
                    command(
                        item,
                        baseline=args.baseline,
                        model=args.model,
                        budget_usd=args.budget_usd,
                    )
                )
            )
        return 0

    if not args.confirm_paid_run:
        cap = args.budget_usd * len(chosen)
        print(
            f"Not run: {len(chosen)} run(s) would call {args.model}, capped at ${cap:.2f} in all. "
            "Add --confirm-paid-run to run them.",
            file=sys.stderr,
        )
        return 2
    if shutil.which("claude") is None:
        print("claude is not on PATH: install Claude Code first.", file=sys.stderr)
        return 2
    total = 0.0
    for item in chosen:
        folder, facts = run_one(
            item,
            baseline=args.baseline,
            model=args.model,
            budget_usd=args.budget_usd,
            out=args.out,
        )
        total += facts.cost_usd or 0.0
        loaded = "loaded" if skill_loaded(facts, item.skill) else "NOT loaded"
        print(
            f"eval {item.id}: skill {loaded}, cost ${facts.cost_usd or 0:.4f}, sheet {folder}"
        )
    print(
        f"Total cost: ${total:.4f}. Grade each sheet.md by reading its transcript.jsonl."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
