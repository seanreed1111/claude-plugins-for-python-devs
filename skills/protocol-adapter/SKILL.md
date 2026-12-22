---
name: protocol-adapter
description: Use when adding a new implementation of an existing typing.Protocol in a Python project built as ports and adapters, or when adding a brand-new Protocol (a new seam). Covers the Protocol, the adapter, the in-memory fake, the tests and the wiring in the composition root and settings, end to end.
---

# Add an adapter (or a new Protocol)

An adapter is done only when all five pieces exist: **Protocol, adapter, fake, tests, wiring.** Don't stop after the adapter file.

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project and find the Protocols, adapters, composition root, fakes and settings (section 0).
2. Decide the case: a new implementation of an existing Protocol, or a new Protocol (section 1).
3. For a new Protocol only, write the Protocol (section 2).
4. Write the adapter (section 3).
5. For a new Protocol, write the in-memory fake (section 4).
6. Write the tests, including the fake-versus-real contract tests (section 5).
7. Wire the adapter into the composition root and the settings (section 6).
8. Run the checks and the import-boundary command (section 7).

**Done when:** the section 7 commands pass and the import-boundary command prints nothing.

Versions this skill was checked against (PyPI, 22 December 2026):

| Package | Version | Role |
|---|---|---|
| Python | 3.12+ | `typing.Protocol` |
| `pydantic` | 2.14.4 | Domain models the Protocol's methods take and return; the settings class (pydantic-settings) |
| `pytest` | 9.2.0 | Tests and the fake-versus-real contract tests |
| `ty` | 1.5.0 | Checks that the adapter and the fake match the Protocol |

## 0. Read the project first

The project's own layout and rules win over this skill. Find:

- **Where the Protocols live:** `rg -n 'class \w+\(.*Protocol' src`. Often one module such as `ports.py` or `protocols.py`.
- **Where adapters live,** and how they're grouped (by Protocol or by technology). Read one or two existing adapters for the same Protocol.
- **The composition root:** the one module that builds adapters from settings (`app.py`, `container.py`, `main.py`, a `build_*` function). `rg -n 'case "' src` or `rg -ln 'adapters' src` usually finds it.
- **The fakes module** (often `src/pkg/tests/fakes.py`) and the settings class (often `settings.py`, pydantic-settings).
- **Missing pieces:** no fakes module: create `src/<pkg>/tests/fakes.py`. No composition root: stop and ask the user where adapters are wired, recommending `src/<pkg>/app.py` with one `build_<protocol>()` function per Protocol.
- The project's `CLAUDE.md`: import rules, error conventions, any table of adapters you must update.
- **Files that change together,** if the `code-health` plugin is installed: call its `change_coupling` tool with `path` set to the Protocol's module (and to an existing adapter). It lists the files that usually change with them, so none gets forgotten; coupling that crosses from the core into one adapter's internals is a leaky seam worth mentioning.

## 1. Which case?

- **New implementation of an existing Protocol:** skip step 2. The fake usually exists already.
- **New Protocol:** do every step. First check whether a standard interface already covers the seam (a framework's base class, the logging or tracing API, `collections.abc`). If it does, that interface *is* the seam; don't wrap it again.

## 2. The Protocol (new seams only)

```python
class ItemSource(Protocol):
    name: str

    def fetch(self, since: datetime) -> Iterable[Item]: ...
```

- Methods take and return the project's domain models (Pydantic models or dataclasses from its domain module), never a third-party client's types.
- Keep it minimal: only what callers need today.
- Add `@runtime_checkable` only if a caller really uses `isinstance`.
- To extend a Protocol, subclass it: `class LabeledItemSource(ItemSource, Protocol): ...`

### Async seams

When the adapter wraps an async client (an `httpx2.AsyncClient`, the `async-http` skill), the Protocol's methods are `async def`, the fake's are too, and tests use `pytestmark = pytest.mark.anyio` (`async-http`, section 4). Never put a sync Protocol in front of an async client, or mix the two in one Protocol.

```python
class AsyncItemSource(Protocol):
    async def fetch(self, since: datetime) -> list[Item]: ...


@dataclass
class FakeAsyncItemSource:
    items: list[Item] = field(default_factory=list)

    async def fetch(self, since: datetime) -> list[Item]:
        return [i for i in self.items if i.published_at >= since]
```

## 3. The adapter

```python
class JsonlItemSource:  # no Protocol base class: conformance is structural
    name = "jsonl"

    def __init__(self, path: Path) -> None:
        self._path = path

    def fetch(self, since: datetime) -> Iterable[Item]:
        try:
            lines = self._path.read_text().splitlines()
        except OSError as exc:
            raise AppError(Code.SOURCE_FETCH_FAILED, f"cannot read {self._path}", url=str(self._path)) from exc
        items = [Item.model_validate(json.loads(line)) for line in lines if line.strip()]
        return [i for i in items if i.published_at >= since]
```

- **Don't inherit from the Protocol.** The type checker checks conformance where the adapter is assigned to the Protocol type (the wiring and the test).
- **Inject everything that does I/O or varies** through the constructor: clients, clocks, paths, URLs, credentials (from settings). Never build a client, read config or call `datetime.now()` inside the adapter. That's what lets tests and replays swap them.
- **Imports:** the Protocol and domain modules, the project's error and observability modules, and the third-party library being adapted. Never another adapter, and never the composition root.
- **Errors:** translate the library's exceptions into the project's own error type with a stable code and the context that names the bad input (see the `structlog-errors` skill). Don't log and re-raise.
- If the project traces external calls, open a span around them with its tracing helper.

## 4. The fake (new Protocols)

Add one in-memory fake per Protocol to the fakes module: a dataclass with lists or dicts, deterministic, no I/O. Annotate the field (`items: list[Item] = field(default_factory=list)`) so ty sees the element type.

## 5. Tests

In the test folder for adapters (follow the project's layout):

1. **Conformance:** assign the adapter to the Protocol type so the type checker fails if it drifts:
   ```python
   def test_jsonl_source_conforms() -> None:
       source: ItemSource = JsonlItemSource(Path("x.jsonl"))
       assert source.name == "jsonl"
   ```
2. **Contract:** the Protocol's behaviour, parametrized over factories for the fake and the real adapter, so they can't disagree. Each factory takes the same items and returns an `ItemSource`; the JSONL one writes them to a file first:
   ```python
   # src/pkg/adapters/tests/test_item_source_contract.py
   from collections.abc import Callable
   from datetime import UTC, datetime
   from pathlib import Path

   import pytest

   from pkg.adapters.jsonl import JsonlItemSource
   from pkg.models import Item
   from pkg.ports import ItemSource
   from pkg.tests.fakes import FakeItemSource

   type MakeSource = Callable[[list[Item]], ItemSource]

   JAN = Item(id="a", published_at=datetime(2026, 1, 1, tzinfo=UTC), text="")
   JUN = Item(id="b", published_at=datetime(2026, 6, 1, tzinfo=UTC), text="")


   def fake_source(items: list[Item], _: Path) -> ItemSource:
       return FakeItemSource(items=items)


   def jsonl_source(items: list[Item], tmp_path: Path) -> ItemSource:
       path = tmp_path / "items.jsonl"
       path.write_text("".join(item.model_dump_json() + "\n" for item in items))
       return JsonlItemSource(path)


   FACTORIES: dict[str, Callable[[list[Item], Path], ItemSource]] = {
       "fake": fake_source,
       "jsonl": jsonl_source,
   }


   # One run per factory, with ids "fake" and "jsonl".
   @pytest.fixture(params=sorted(FACTORIES))
   def make_source(request: pytest.FixtureRequest, tmp_path: Path) -> MakeSource:
       factory = FACTORIES[request.param]
       return lambda items: factory(items, tmp_path)


   def test_fetch_returns_items_on_or_after_since(make_source: MakeSource) -> None:
       source = make_source([JAN, JUN])
       assert list(source.fetch(since=datetime(2026, 3, 1, tzinfo=UTC))) == [JUN]


   def test_fetch_from_an_empty_source_returns_nothing(make_source: MakeSource) -> None:
       assert list(make_source([]).fetch(since=datetime(2026, 1, 1, tzinfo=UTC))) == []
   ```
3. **Error paths:** the right error code, retryable flag and context for each failure the adapter translates.
4. **No network:** use saved responses under the adapter package's `tests/fixtures/`. The adapter's tests sit in that package's own `tests/` folder. Mark anything that truly needs the network with the project's `live` marker (or equivalent) so it's out of the default run.

See the `pytest` skill for fixtures, naming and parametrize.

## 6. Wiring

1. **Composition root:** add the adapter to the factory for its Protocol, keyed by a short name that comes from settings:
   ```python
   def build_item_source(settings: Settings) -> ItemSource:
       match settings.source:
           case "jsonl":
               return JsonlItemSource(settings.jsonl_path)
           case "fake":
               return FakeItemSource()
           case other:
               raise AppError(Code.CONFIG_BAD_ADAPTER, f"unknown source {other!r}", key="source", value=other)
   ```
   The composition root is the only module that imports adapters.
2. **Settings:** add the adapter's keys to the settings class with safe defaults and a description, and to any example config file. If the choice is a fixed set, make the field a `Literal[...]` so bad values fail at startup. That holds with only two adapters too, since more can be added; a setting that can only ever have two values is a `bool` named for what `true` means, such as `<field>_is_<value>` or `cache_uses_redis`, instead (see the `python-project-setup` skill).
3. **CLI:** if users pick the adapter by a flag, the flag sets the settings field. The CLI never imports the adapter.

## 7. Check

Run the project's own commands from `CLAUDE.md`. In a uv project with ruff and ty that's usually:

```bash
uv run ruff check . && uv run ruff format --check .
uv run ty check
uv run pytest
```

Then confirm the import boundary held (replace `pkg` with the package name from `pyproject.toml`):

```bash
rg -l 'pkg\.adapters' src/pkg | rg -v 'src/pkg/(adapters/|app\.py)'   # adapters imported only by the composition root: must print nothing
```

If the project documents its adapters in a table (README, spec or `CLAUDE.md`), add the new one there.
