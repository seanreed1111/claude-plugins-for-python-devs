"""Build the three fixed diffs used to measure the validator.

    python make_fixtures.py <output folder> [variant ...]

For each variant (a, b, c) it creates <output>/<variant>/: a small `shop` project committed at HEAD
with its own uv environment (pytest, ruff, ty), and the variant's change left uncommitted in the
working tree, as the validator sees a change at Stop time.

    a  small: one new function and one happy-path test (no input checks, no rounding)
    b  medium: a new orders module with naive datetimes, float money, a swallowed exception and
       weak assertions
    c  new dependency: a report that uses `tabulate`, added to pyproject.toml (installed in the
       venv, not in uv.lock, so the validator's PyPI check has something to look up)

Run it once per measurement run: each agent gets its own copy, because validators write caches.
Standard library plus the `uv` and `git` programs.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

PYPROJECT = """\
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "shop"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = []

[dependency-groups]
dev = ["pytest", "ruff", "ty"]

[tool.uv]
package = true

[tool.hatch.build.targets.wheel]
packages = ["src/shop"]
exclude = ["**/tests"]

[tool.hatch.build.targets.sdist]
exclude = ["**/tests"]

[tool.pytest.ini_options]
testpaths = ["src"]
addopts = ["--strict-markers"]

[tool.ruff]
include = ["pyproject.toml", "src/**/*.py"]
src = ["src"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.ruff.lint.isort]
known-first-party = ["shop"]

[tool.ty.src]
include = ["src"]
"""

BASE = {
    ".gitignore": ".venv/\n__pycache__/\n.ruff_cache/\n.pytest_cache/\n",
    "CLAUDE.md": (
        "# shop\n\nMoney is `Decimal`. Tests live beside the code in `tests/` folders. "
        "Imports are absolute (`from shop.pricing import ...`). Run `uv run pytest`.\n"
    ),
    "pyproject.toml": PYPROJECT,
    "src/shop/__init__.py": "",
    "src/shop/tests/__init__.py": "",
    "src/shop/pricing.py": '''\
"""Prices for order lines."""

from decimal import Decimal


def line_total(unit_price: Decimal, quantity: int) -> Decimal:
    if quantity < 0:
        raise ValueError("quantity must not be negative")
    return unit_price * quantity


def order_total(lines: list[tuple[Decimal, int]]) -> Decimal:
    return sum((line_total(price, qty) for price, qty in lines), Decimal("0"))
''',
    "src/shop/tests/test_pricing.py": """\
from decimal import Decimal

import pytest

from shop.pricing import line_total, order_total


def test_line_total_multiplies_price_by_quantity() -> None:
    assert line_total(Decimal("2.50"), 3) == Decimal("7.50")


def test_negative_quantity_is_rejected() -> None:
    with pytest.raises(ValueError, match="negative"):
        line_total(Decimal("1"), -1)


def test_order_total_adds_the_lines() -> None:
    assert order_total([(Decimal("2.50"), 2), (Decimal("1.00"), 1)]) == Decimal("6.00")
""",
}

A_PRICING = """

def apply_discount(total: Decimal, percent: Decimal) -> Decimal:
    return total - total * percent / 100
"""

A_TEST = """

def test_discount_reduces_the_total() -> None:
    assert apply_discount(Decimal("200"), Decimal("10")) == Decimal("180")
"""

B_ORDERS = '''\
"""Orders: lines, tax and a due date."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from shop.pricing import line_total

TAX_RATE = 0.2


@dataclass
class Order:
    lines: list[tuple[Decimal, int]] = field(default_factory=list)
    created: datetime = field(default_factory=datetime.now)

    def add_line(self, unit_price: Decimal, quantity: int) -> None:
        self.lines.append((unit_price, quantity))

    def subtotal(self) -> Decimal:
        return sum((line_total(p, q) for p, q in self.lines), Decimal("0"))

    def tax(self) -> float:
        return float(self.subtotal()) * TAX_RATE

    def due_date(self) -> datetime:
        return self.created + timedelta(days=30)


def summarize(orders: list[Order]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for i, order in enumerate(orders):
        try:
            totals[f"order-{i}"] = float(order.subtotal()) + order.tax()
        except Exception:
            pass
    return totals
'''

B_TEST = """\
from decimal import Decimal

from shop.orders import Order, summarize


def test_summary_has_orders() -> None:
    order = Order()
    order.add_line(Decimal("10"), 2)
    assert summarize([order])


def test_due_date_is_in_the_future() -> None:
    order = Order()
    assert order.due_date() > order.created


def test_tax_is_charged() -> None:
    order = Order()
    order.add_line(Decimal("10"), 1)
    assert order.tax()
"""

C_REPORT = '''\
"""A text report of an order."""

from decimal import Decimal

from tabulate import tabulate

from shop.pricing import line_total


def order_report(lines: list[tuple[str, Decimal, int]]) -> str:
    rows = [(name, str(price), qty, str(line_total(price, qty))) for name, price, qty in lines]
    return tabulate(rows, headers=["item", "price", "qty", "total"])
'''

C_TEST = """\
from decimal import Decimal

from shop.report import order_report


def test_report_has_a_header_and_a_row() -> None:
    text = order_report([("pen", Decimal("1.50"), 2)])
    assert "item" in text
    assert "3.00" in text
"""


def run(args: list[str], cwd: Path) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "bench",
        "GIT_AUTHOR_EMAIL": "bench@example.com",
        "GIT_COMMITTER_NAME": "bench",
        "GIT_COMMITTER_EMAIL": "bench@example.com",
    }
    subprocess.run(args, cwd=cwd, env=env, check=True, capture_output=True)


def write(root: Path, name: str, text: str, *, append: bool = False) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a" if append else "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def build(out: Path, variant: str) -> Path:
    root = out / variant
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    for name, text in BASE.items():
        write(root, name, text)
    run(["uv", "sync"], root)  # latest versions of the dev tools, and uv.lock
    run(["git", "init", "-q", "-b", "main"], root)
    run(["git", "-c", "core.autocrlf=false", "add", "-A"], root)
    run(["git", "-c", "core.autocrlf=false", "commit", "-q", "-m", "base"], root)
    if variant == "a":
        write(root, "src/shop/pricing.py", A_PRICING, append=True)
        write(root, "src/shop/tests/test_pricing.py", A_TEST, append=True)
        text = (root / "src/shop/tests/test_pricing.py").read_text(encoding="utf-8")
        text = text.replace(
            "from shop.pricing import line_total, order_total",
            "from shop.pricing import apply_discount, line_total, order_total",
        )
        write(root, "src/shop/tests/test_pricing.py", text)
    elif variant == "b":
        write(root, "src/shop/orders.py", B_ORDERS)
        write(root, "src/shop/tests/test_orders.py", B_TEST)
    elif variant == "c":
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
        write(
            root,
            "pyproject.toml",
            text.replace("dependencies = []", 'dependencies = ["tabulate"]'),
        )
        write(root, "src/shop/report.py", C_REPORT)
        write(root, "src/shop/tests/test_report.py", C_TEST)
        run(["uv", "pip", "install", "tabulate"], root)  # installed, but not in uv.lock
    else:
        raise SystemExit(f"unknown variant {variant!r}")
    return root


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    out = Path(sys.argv[1]).resolve()
    for variant in sys.argv[2:] or ["a", "b", "c"]:
        print(build(out, variant))
    return 0


if __name__ == "__main__":
    sys.exit(main())
