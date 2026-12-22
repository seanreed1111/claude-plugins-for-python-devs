"""Check Mermaid diagrams in Markdown for the rules that make them readable on GitHub.

The rules are the `architecture-diagrams` skill's readability checklist
(skills/architecture-diagrams/SKILL.md): accessible title and description, at most 15 nodes and
20 edges, labelled one-way arrows, boundaries named by kind, `flowchart TB` rather than wide `LR`
layouts, no diagram types or settings GitHub renders badly, and prose after every diagram.

    python3 hooks/diagram_check.py check [--render] [--mermaid-cli PATH] [--column-px 900] \
        [--exclude GLOB]... PATH...

checks every ```mermaid fence in .md and .mdx files and every .mmd file (folders are searched
recursively), prints one line per finding, and exits 0 when no error is left (warnings allowed),
1 when at least one is, and 2 on a usage error. `gate.py` imports it for the edit hook, and CI runs
the check command.

With --render, each block is also rendered with the `mermaid` CLI (the npm package `mermaid`,
13.0.0 or later): a block that fails to render is an error, and so is one whose text would be
under 12 px once GitHub shrinks it to the page column. Without the CLI, render checks are skipped
with a note.

A deliberate exception is allowed inside the block with a comment that gives a reason:

    %% python-dev-toolkit: allow[DG002] the full pipeline is the point of this diagram

The parser is line-based, not a full Mermaid grammar: what it can't read becomes a DG000 warning
naming the line. Standard library only; Python 3.11+.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

EXTENSIONS = {".md", ".mdx", ".mmd"}
SKIP_DIRS = {".git", "node_modules", ".venv"}
MAX_BYTES = 1_000_000
COLUMN_PX = 900
MIN_TEXT_PX = 12.0
DEFAULT_FONT_PX = 16.0
RENDER_TIMEOUT_S = 20

MAX_NODES = 15
WARN_NODES = 12
MAX_EDGES = 20
MAX_LR_NODES = 6
MAX_PARTICIPANTS = 5
KEY_WINDOW = 15  # lines after the closing fence in which a `| Key` table must start

BOUNDARY_KINDS = ("System:", "Container:", "Layer:", "Deployment:", "Trust:")
RECIPE_CLASSES = {"person", "system", "container", "component", "datastore", "external"}
UNSUPPORTED_TYPES = {
    "architecture",
    "architecture-beta",
    "block",
    "block-beta",
    "flowchart-elk",
}

RULES = {
    "DG000": "Unreadable line or allow comment without a reason",
    "DG001": "Missing accTitle or accDescr",
    "DG002": "Too many nodes",
    "DG003": "Too many edges",
    "DG004": "Edge without a label",
    "DG005": "Two-way edge",
    "DG006": "Subgraph without a boundary label",
    "DG007": "Unsupported diagram type or setting",
    "DG008": "Node without a [type] line",
    "DG009": "Wide LR or RL layout",
    "DG010": "Ad-hoc style or classDef without a key",
    "DG011": "Too many sequence participants",
    "DG012": "No prose after the diagram",
    "DG100": "Diagram does not render",
    "DG101": "Rendered text too small to read",
}

FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})mermaid\s*$")
SRC_REFERENCE = re.compile(r"(?<!\\)\{\{([^}|]+)(?:\|[^}]*)?\}\}")
ALLOW = re.compile(
    r"%%\s*python-dev-toolkit:\s*allow\[(DG\d{3}(?:\s*,\s*DG\d{3})*)\]\s*(.*)$"
)
ACC_TITLE = re.compile(r"^\s*accTitle\s*:")
ACC_DESCR = re.compile(r"^\s*accDescr\s*(:|\{)")
INIT_DIRECTIVE = re.compile(r"%%\{\s*init")
ELK_LAYOUT = re.compile(r"^\s*layout\s*:\s*elk\b")
STRING = re.compile(r'"[^"]*"')
DROPPED = re.compile(
    r"^\s*(%%|accTitle\b|classDef\b|class\b|style\b|linkStyle\b|click\b|direction\b|end\s*$)"
)
SUBGRAPH = re.compile(r"^\s*subgraph\b\s*(.*)$")
NODE_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*")
CLASS_SUFFIX = re.compile(r":::[A-Za-z_][\w-]*")
TEXT_LINK = re.compile(
    r"(?P<head>[<ox]?)(?P<open>--|==|-\.)(?![-=>.])\s*(?P<text>[^\s>|].*?)\s*"
    r"(?P<close>-{2,}>|-{3,}|={2,}>|={3,}|\.-+>|\.-+|-{2,}[ox]|={2,}[ox])"
)
PLAIN_LINK = re.compile(
    r"(?P<head>[<ox]?)(?P<body>-{2,}>|={2,}>|-\.+->|-{2,}[ox](?![\w])|={2,}[ox](?![\w])"
    r"|-{3,}|={3,}|-\.+-|~{3,})"
)
PIPE_LABEL = re.compile(r"\s*\|([^|]*)\|")
SHAPE_CLOSE = {"[": "]", "(": ")", "{": "}", ">": "]"}
PARTICIPANT = re.compile(r"^\s*(participant|actor)\s+")
KEY_TABLE = re.compile(r"^\s*\|\s*Key\s*\|")
FONT_VAR = re.compile(r"--mermaid-fontSize,\s*(\d+(?:\.\d+)?)px")
FONT_ATTR = re.compile(r'font-size="(\d+(?:\.\d+)?)(?:px)?"')
VIEWBOX = re.compile(r'viewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+[\d.]+\s*"')


@dataclass(frozen=True)
class Finding:
    rule: str  # DG000 to DG101
    severity: str  # "error" or "warning"
    line: int  # 1-based line in the file
    message: str
    suppressed: bool = False
    suppression: str = ""  # the allow comment's reason, when suppressed


@dataclass
class Block:
    """One Mermaid diagram: its source lines with their line numbers in the file."""

    fence_line: int  # line of the opening fence (1 for a .mmd file)
    close_line: int  # line of the closing fence, or the last line when unclosed
    lines: list[tuple[int, str]]
    after: list[str] = field(default_factory=list)  # file lines after the closing fence
    in_markdown: bool = True

    @property
    def text(self) -> str:
        return "\n".join(text for _, text in self.lines)


@dataclass
class Flowchart:
    nodes: dict[str, str] = field(default_factory=dict)  # id -> label text
    shapes: dict[str, str] = field(
        default_factory=dict
    )  # id -> opening shape character
    node_lines: dict[str, int] = field(default_factory=dict)
    # (source, target, labelled, two-way, line, arrow text)
    edges: list[tuple[str, str, bool, bool, int, str]] = field(default_factory=list)
    subgraphs: list[tuple[str, str | None, int]] = field(
        default_factory=list
    )  # id, label, line
    classes: set[str] = field(default_factory=set)
    styles: list[int] = field(default_factory=list)
    unparsed: list[int] = field(default_factory=list)


# --- Finding blocks ---------------------------------------------------------------------------


def strip_src_references(text: str) -> str:
    """In an architecture .src.md, `{{path|needle}}` becomes `path`, as the builder's links do."""
    return SRC_REFERENCE.sub(lambda m: m.group(1).strip(), text)


def find_blocks(text: str, *, whole_file: bool = False) -> list[Block]:
    """Every ```mermaid block in Markdown text, or the whole text for a .mmd file."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if whole_file:
        return [
            Block(1, len(lines), list(enumerate(lines, start=1)), in_markdown=False)
        ]
    blocks: list[Block] = []
    index = 0
    while index < len(lines):
        match = FENCE_OPEN.match(lines[index])
        if not match:
            index += 1
            continue
        fence = match.group(1)
        close = re.compile(rf"^ {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}\s*$")
        end = index + 1
        while end < len(lines) and not close.match(lines[end]):
            end += 1
        body = [(number + 1, lines[number]) for number in range(index + 1, end)]
        closed = end < len(lines)
        blocks.append(
            Block(
                fence_line=index + 1,
                close_line=end + 1 if closed else len(lines),
                lines=body,
                after=lines[end + 1 :] if closed else [],
            )
        )
        index = end + 1
    return blocks


def has_mermaid(text: str) -> bool:
    """True when Markdown text holds at least one ```mermaid block."""
    return any(FENCE_OPEN.match(line) for line in text.splitlines())


def diagram_type(block: Block) -> tuple[str, str, int]:
    """The type word (`graph` counted as `flowchart`), the rest of that line, and its line number.
    Blank lines, %% comments and a leading `---` frontmatter block are skipped."""
    in_frontmatter = False
    seen_content = False
    for number, raw in block.lines:
        line = raw.strip()
        if not seen_content and line == "---":
            in_frontmatter = not in_frontmatter
            continue
        if in_frontmatter or not line or line.startswith("%%"):
            continue
        seen_content = True
        word, _, rest = line.partition(" ")
        if word == "graph":
            word = "flowchart"
        return word, rest.strip(), number
    return "", "", block.fence_line


# --- Allow comments ---------------------------------------------------------------------------


def allows(block: Block) -> tuple[dict[str, str], list[Finding]]:
    """Rule ids the block allows, each with its reason, and a DG000 error for each allow comment
    without a reason."""
    allowed: dict[str, str] = {}
    problems: list[Finding] = []
    for number, line in block.lines:
        match = ALLOW.search(line)
        if not match:
            continue
        reason = match.group(2).strip()
        if not reason:
            problems.append(
                Finding(
                    "DG000",
                    "error",
                    number,
                    "allow comment has no reason, so it does not apply",
                )
            )
            continue
        for rule in match.group(1).split(","):
            allowed.setdefault(rule.strip(), reason)
    return allowed, problems


# --- Flowchart parsing ------------------------------------------------------------------------


def skip_shape(statement: str, position: int) -> tuple[int, str]:
    """From an opening shape character, the position after its matching closer and the text inside,
    or (-1, "") when it isn't closed. Strings were emptied before this, so brackets inside labels
    can't confuse it."""
    if statement[position] == ">":  # the asymmetric shape: >text]
        end = statement.find("]", position)
        return (end + 1, statement[position + 1 : end]) if end >= 0 else (-1, "")
    depth = 0
    for index in range(position, len(statement)):
        char = statement[index]
        if char in "[({":
            depth += 1
        elif char in "])}":
            depth -= 1
            if depth == 0:
                return index + 1, statement[position + 1 : index]
    return -1, ""


def label_text(inner: str, strings: list[str]) -> str:
    """A shape's text with the string placeholders put back."""
    return re.sub(r'"(\d+)"', lambda m: strings[int(m.group(1))], inner)


def parse_flowchart(block: Block) -> Flowchart:
    chart = Flowchart()
    in_descr = False
    in_frontmatter = False
    seen_type = False
    for number, raw in block.lines:
        line = raw.strip()
        if in_descr:
            if "}" in line:
                in_descr = False
            continue
        if not seen_type:
            if line == "---":
                in_frontmatter = not in_frontmatter
                continue
            if in_frontmatter or not line or line.startswith("%%"):
                continue
            seen_type = True  # the `flowchart TB` line itself
            continue
        if not line:
            continue
        if re.match(r"^accDescr\s*\{", line):
            in_descr = "}" not in line
            continue
        if re.match(r"^accDescr\s*:", line):
            continue
        class_match = re.match(r"^classDef\s+([\w,-]+)", line)
        if class_match:
            chart.classes |= set(class_match.group(1).split(","))
            continue
        if re.match(r"^style\b", line):
            chart.styles.append(number)
            continue
        if DROPPED.match(line):
            continue
        sub = SUBGRAPH.match(line)
        if sub:
            chart.subgraphs.append((*parse_subgraph(sub.group(1)), number))
            continue
        cleaned, strings = number_strings(line)
        for statement in cleaned.split(";"):
            if statement.strip() and not parse_statement(
                statement, strings, number, chart
            ):
                chart.unparsed.append(number)
                break
    for subgraph_id, _, _ in chart.subgraphs:
        if subgraph_id:
            chart.nodes.pop(subgraph_id, None)
            chart.shapes.pop(subgraph_id, None)
    return chart


def number_strings(line: str) -> tuple[str, list[str]]:
    """The line with each "..." string replaced by "N", its index in the returned list, so that
    label text is never read as syntax."""
    strings: list[str] = []

    def keep(match: re.Match[str]) -> str:
        strings.append(match.group(0)[1:-1])
        return f'"{len(strings) - 1}"'

    return STRING.sub(keep, line), strings


def parse_subgraph(rest: str) -> tuple[str, str | None]:
    """A subgraph's id and its quoted label (None when the label isn't quoted)."""
    rest = rest.strip()
    quoted = re.fullmatch(r'"([^"]*)"', rest)
    if quoted:
        return "", quoted.group(1)
    match = re.match(r"([A-Za-z_][\w-]*)\s*(.*)$", rest)
    if not match:
        return "", None
    subgraph_id, tail = match.group(1), match.group(2).strip()
    labelled = re.fullmatch(r'\[\s*"([^"]*)"\s*\]', tail)
    return subgraph_id, labelled.group(1) if labelled else None


def parse_statement(
    statement: str, strings: list[str], number: int, chart: Flowchart
) -> bool:
    """Add one statement's nodes and edges to the chart. False when it can't be read."""
    position = 0
    expect_node = True
    group: list[str] = []
    pending: tuple[list[str], bool, bool, str] | None = (
        None  # left group, labelled, two-way
    )
    length = len(statement)
    while True:
        while position < length and statement[position].isspace():
            position += 1
        if position >= length:
            break
        if expect_node:
            match = NODE_ID.match(statement, position)
            if not match:
                return False
            node = match.group(0)
            position = match.end()
            suffix = CLASS_SUFFIX.match(statement, position)
            if suffix:
                position = suffix.end()
            label = ""
            if position < length and statement[position] in SHAPE_CLOSE:
                chart.shapes.setdefault(node, statement[position])
                end, inner = skip_shape(statement, position)
                if end < 0:
                    return False
                label = label_text(inner, strings)
                position = end
            elif statement.startswith("@{", position):
                end = statement.find("}", position)
                if end < 0:
                    return False
                inner = statement[position + 2 : end]
                found = re.search(r'label\s*:\s*"(\d+)"', inner)
                label = strings[int(found.group(1))] if found else ""
                shape = re.search(r"shape\s*:\s*([\w-]+)", inner)
                if shape and shape.group(1) in {
                    "diamond",
                    "diam",
                    "decision",
                    "question",
                }:
                    chart.shapes.setdefault(node, "{")
                position = end + 1
            suffix = CLASS_SUFFIX.match(statement, position)
            if suffix:
                position = suffix.end()
            if label or node not in chart.nodes:
                chart.nodes[node] = label or chart.nodes.get(node, "")
            chart.node_lines.setdefault(node, number)
            group.append(node)
            expect_node = False
            continue
        if statement[position] == "&":
            position += 1
            expect_node = True
            continue
        link = TEXT_LINK.match(statement, position)
        labelled = False
        if link:
            labelled = bool(resolve(link.group("text"), strings).strip())
            head, arrow = link.group("head"), link.group(0).strip()
            position = link.end()
        else:
            link = PLAIN_LINK.match(statement, position)
            if not link:
                return False
            head, arrow = link.group("head"), link.group(0)
            position = link.end()
            pipe = PIPE_LABEL.match(statement, position)
            if pipe:
                labelled = bool(resolve(pipe.group(1), strings).strip())
                position = pipe.end()
        if pending is not None:
            record_edges(chart, pending, group, number)
        pending = (group, labelled, bool(head), arrow)
        group = []
        expect_node = True
    if expect_node and pending is not None and not group:
        return False  # a dangling arrow
    if pending is not None:
        record_edges(chart, pending, group, number)
    return True


def resolve(text: str, strings: list[str]) -> str:
    """Label text with string placeholders put back (quotes dropped)."""
    return re.sub(r'"(\d+)"', lambda m: strings[int(m.group(1))], text).strip('"')


def record_edges(
    chart: Flowchart,
    pending: tuple[list[str], bool, bool, str],
    targets: list[str],
    number: int,
) -> None:
    sources, labelled, two_way, arrow = pending
    if arrow.startswith("~"):
        return  # an invisible link only nudges the layout
    for source in sources:
        for target in targets:
            chart.edges.append((source, target, labelled, two_way, number, arrow))


# --- The rules --------------------------------------------------------------------------------


def check_block(block: Block) -> list[Finding]:
    """Static findings for one block, before allow comments are applied."""
    findings: list[Finding] = []
    kind, rest, type_line = diagram_type(block)

    titled = any(ACC_TITLE.match(line) for _, line in block.lines)
    described = any(ACC_DESCR.match(line) for _, line in block.lines)
    if not (titled and described):
        missing = " and ".join(
            name
            for name, present in (("accTitle", titled), ("accDescr", described))
            if not present
        )
        findings.append(
            Finding("DG001", "error", block.fence_line, f"diagram has no {missing}")
        )

    if kind in UNSUPPORTED_TYPES or kind.startswith("C4"):
        findings.append(
            Finding(
                "DG007",
                "error",
                type_line,
                f"`{kind}` diagrams render badly on GitHub; use flowchart or sequenceDiagram",
            )
        )
    for number, line in block.lines:
        if INIT_DIRECTIVE.search(line):
            findings.append(
                Finding(
                    "DG007",
                    "error",
                    number,
                    "%%{init}%% directives are deprecated; change the layout instead",
                )
            )
        if ELK_LAYOUT.match(line):
            findings.append(
                Finding(
                    "DG007", "error", number, "`layout: elk` is not available on GitHub"
                )
            )

    if kind == "flowchart":
        findings += check_flowchart(block, rest, type_line)
    elif kind == "sequenceDiagram":
        participants = sum(1 for _, line in block.lines if PARTICIPANT.match(line))
        if participants > MAX_PARTICIPANTS:
            findings.append(
                Finding(
                    "DG011",
                    "warning",
                    type_line,
                    f"{participants} participants; at most {MAX_PARTICIPANTS} keep the "
                    "diagram narrow enough to read",
                )
            )

    if block.in_markdown:
        following = next((line for line in block.after if line.strip()), None)
        if following is None or re.match(r"^ {0,3}(#|`{3,}|~{3,})", following):
            findings.append(
                Finding(
                    "DG012",
                    "warning",
                    block.close_line,
                    "no prose after the diagram saying what it shows",
                )
            )
    return findings


def check_flowchart(block: Block, direction: str, type_line: int) -> list[Finding]:
    chart = parse_flowchart(block)
    findings: list[Finding] = []
    for number in chart.unparsed:
        findings.append(
            Finding("DG000", "warning", number, "line could not be read; not checked")
        )

    count = len(chart.nodes)
    if count > MAX_NODES:
        findings.append(
            Finding(
                "DG002",
                "error",
                block.fence_line,
                f"{count} nodes; split the diagram (at most {MAX_NODES})",
            )
        )
    elif count > WARN_NODES:
        findings.append(
            Finding(
                "DG002",
                "warning",
                block.fence_line,
                f"{count} nodes; close to the limit of {MAX_NODES}",
            )
        )
    if len(chart.edges) > MAX_EDGES:
        findings.append(
            Finding(
                "DG003",
                "error",
                block.fence_line,
                f"{len(chart.edges)} edges; split the diagram (at most {MAX_EDGES})",
            )
        )

    architecture = bool(chart.subgraphs) or bool(chart.classes & RECIPE_CLASSES)
    for source, target, labelled, two_way, number, arrow in chart.edges:
        if two_way:
            findings.append(
                Finding(
                    "DG005",
                    "error",
                    number,
                    f'edge "{source} {arrow} {target}" points both ways; use two '
                    "one-way arrows",
                )
            )
        needs_label = architecture or chart.shapes.get(source) == "{"
        if needs_label and not labelled:
            findings.append(
                Finding(
                    "DG004",
                    "error",
                    number,
                    f'edge "{source} {arrow} {target}" has no label',
                )
            )

    for subgraph_id, label, number in chart.subgraphs:
        name = subgraph_id or "subgraph"
        if label is None:
            findings.append(
                Finding(
                    "DG006",
                    "error",
                    number,
                    f'subgraph {name} has no quoted label like "System: Order Service"',
                )
            )
        elif not label.strip().startswith(BOUNDARY_KINDS):
            findings.append(
                Finding(
                    "DG006",
                    "error",
                    number,
                    f'subgraph label "{label}" does not start with System:, Container:, '
                    "Layer:, Deployment: or Trust:",
                )
            )

    if architecture:
        for node, label in chart.nodes.items():
            if "[" not in label:
                findings.append(
                    Finding(
                        "DG008",
                        "warning",
                        chart.node_lines.get(node, block.fence_line),
                        f"node {node} has no [type: technology] line",
                    )
                )

    if direction.split()[:1] in (["LR"], ["RL"]) and count > MAX_LR_NODES:
        findings.append(
            Finding(
                "DG009",
                "warning",
                type_line,
                f"{direction.split()[0]} with {count} nodes renders wide; use TB",
            )
        )

    for number in chart.styles:
        findings.append(
            Finding(
                "DG010",
                "warning",
                number,
                "style line; use the recipe classDef set and a key table",
            )
        )
    if block.in_markdown and chart.classes & RECIPE_CLASSES:
        window = block.after[:KEY_WINDOW]
        if not any(KEY_TABLE.match(line) for line in window):
            findings.append(
                Finding(
                    "DG010",
                    "warning",
                    block.close_line,
                    f"classDef colours with no | Key table in the {KEY_WINDOW} lines after "
                    "the diagram",
                )
            )
    return findings


# --- Rendering --------------------------------------------------------------------------------


def find_cli(explicit: str | None) -> str | None:
    """The mermaid CLI to render with, or None when there isn't one."""
    if explicit:
        return explicit if Path(explicit).exists() or shutil.which(explicit) else None
    return shutil.which("mermaid")


def render_block(block: Block, cli: str, column_px: int) -> list[Finding]:
    """DG100 when the block doesn't render, DG101 when its text would be under 12 px."""
    try:
        result = subprocess.run(
            [cli, "render", "-", "--format", "svg"],
            check=False,
            input=block.text,
            capture_output=True,
            text=True,
            timeout=RENDER_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [Finding("DG100", "error", block.fence_line, f"could not render: {exc}")]
    if result.returncode != 0:
        message = (
            result.stderr.strip() or result.stdout.strip() or "no message"
        ).splitlines()
        return [
            Finding(
                "DG100",
                "error",
                block.fence_line,
                f"mermaid render failed: {message[0][:300]}",
            )
        ]
    width = VIEWBOX.search(result.stdout)
    if not width:
        return []
    font_match = FONT_VAR.search(result.stdout) or FONT_ATTR.search(result.stdout)
    font = float(font_match.group(1)) if font_match else DEFAULT_FONT_PX
    pixels = float(width.group(1))
    if pixels <= column_px:
        return []
    shown = font * column_px / pixels
    if shown >= MIN_TEXT_PX:
        return []
    return [
        Finding(
            "DG101",
            "error",
            block.fence_line,
            f"renders {pixels:.0f} px wide, so its {font:g} px text shows at {shown:.1f} px "
            f"in a {column_px} px column; change the layout or split it",
        )
    ]


# --- Files ------------------------------------------------------------------------------------


def check_text(
    text: str,
    path_name: str,
    *,
    render_cli: str | None = None,
    column_px: int = COLUMN_PX,
) -> list[Finding]:
    """Findings for one file's text, with allow comments applied. `path_name` decides how the text
    is read: a .mmd file is one diagram, a .src.md file has its {{...}} references stripped."""
    if path_name.endswith(".src.md"):
        text = strip_src_references(text)
    blocks = find_blocks(text, whole_file=path_name.endswith(".mmd"))
    findings: list[Finding] = []
    for block in blocks:
        allowed, problems = allows(block)
        found = check_block(block)
        if render_cli:
            found += render_block(block, render_cli, column_px)
            if diagram_type(block)[0] == "gantt":
                # A gantt chart is drawn to the width of its column, so its rendered width
                # says nothing about how small its text will be.
                found = [f for f in found if f.rule != "DG101"]
        for finding in found:
            reason = allowed.get(finding.rule)
            if reason:
                finding = Finding(
                    finding.rule,
                    finding.severity,
                    finding.line,
                    finding.message,
                    suppressed=True,
                    suppression=reason,
                )
            findings.append(finding)
        findings += problems
    return sorted(findings, key=lambda f: (f.line, f.rule))


def check_file(
    path: Path, *, render_cli: str | None = None, column_px: int = COLUMN_PX
) -> list[Finding]:
    try:
        if path.stat().st_size > MAX_BYTES:
            return [
                Finding("DG000", "warning", 1, "file larger than 1 MB, not checked")
            ]
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        return [Finding("DG000", "warning", 1, f"file could not be read: {exc}")]
    return check_text(text, path.name, render_cli=render_cli, column_px=column_px)


def diagram_files(target: Path) -> list[Path]:
    """A file, or every .md, .mdx and .mmd file under a folder, in a stable order."""
    if target.is_file():
        return [target]
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        found += [
            Path(dirpath) / name
            for name in sorted(filenames)
            if Path(name).suffix.lower() in EXTENSIONS
        ]
    return found


def display(path: Path) -> str:
    """A path relative to the current folder in POSIX form, when it is inside it."""
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def format_finding(path: str, finding: Finding) -> str:
    if finding.suppressed:
        return (
            f"{path}:{finding.line}: {finding.rule} suppressed: {finding.suppression}"
        )
    return (
        f"{path}:{finding.line}: {finding.rule} {finding.severity}: {finding.message}"
    )


def escape_annotation(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    return escape_annotation(text).replace(":", "%3A").replace(",", "%2C")


def check(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="diagram_check.py check",
        description="Check Mermaid diagrams in .md, .mdx and .mmd files for readability.",
    )
    parser.add_argument(
        "--render",
        action="store_true",
        help="also render each block with the mermaid CLI and check its rendered text size",
    )
    parser.add_argument(
        "--mermaid-cli",
        default=None,
        metavar="PATH",
        help="the mermaid CLI to render with (default: `mermaid` on PATH)",
    )
    parser.add_argument(
        "--column-px",
        type=int,
        default=COLUMN_PX,
        metavar="PX",
        help=f"page column width for the text-size check (default {COLUMN_PX})",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="fnmatch glob matched against each path relative to the current folder",
    )
    parser.add_argument("paths", nargs="+", metavar="PATH")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    if args.column_px <= 0:
        print("diagram_check: --column-px must be positive", file=sys.stderr)
        return 2

    files: list[Path] = []
    for raw in args.paths:
        target = Path(raw)
        if not target.exists():
            print(f"diagram_check: no such file or folder: {raw}", file=sys.stderr)
            return 2
        if target.is_file() and target.suffix.lower() not in EXTENSIONS:
            print(
                f"diagram_check: not a .md, .mdx or .mmd file: {raw}", file=sys.stderr
            )
            return 2
        files += diagram_files(target)

    cli = None
    if args.render or args.mermaid_cli:
        cli = find_cli(args.mermaid_cli)
        if cli is None:
            print(
                "diagram_check: note: no mermaid CLI found (npm package `mermaid` 13.0.0 or "
                "later), so DG100 and DG101 were not checked",
                file=sys.stderr,
            )

    results: list[tuple[str, Finding]] = []
    checked = 0
    for path in dict.fromkeys(files):
        name = display(path)
        if any(fnmatch.fnmatch(name, pattern) for pattern in args.exclude):
            continue
        checked += 1
        results += [
            (name, f)
            for f in check_file(path, render_cli=cli, column_px=args.column_px)
        ]

    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    for name, finding in results:
        print(format_finding(name, finding))
        if in_actions and not finding.suppressed:
            print(
                f"::{finding.severity} file={escape_property(name)},line={finding.line},"
                f"title={finding.rule}::{escape_annotation(finding.message)}"
            )
    errors = [f for _, f in results if not f.suppressed and f.severity == "error"]
    warnings = [f for _, f in results if not f.suppressed and f.severity == "warning"]
    print(
        f"diagram_check: {checked} file{'s' if checked != 1 else ''} checked, "
        f"{len(errors)} error{'s' if len(errors) != 1 else ''}, "
        f"{len(warnings)} warning{'s' if len(warnings) != 1 else ''}",
        file=sys.stderr,
    )
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "check":
        print(
            "usage: diagram_check.py check [--render] [--mermaid-cli PATH] [--column-px PX] "
            "[--exclude GLOB]... PATH...",
            file=sys.stderr,
        )
        return 2
    return check(argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
