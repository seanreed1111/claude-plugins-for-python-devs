---
name: python-project-setup
description: Use when creating a new Python project or bringing an existing one onto the standard toolchain - uv, hatchling as build backend, hatch for versioning, src layout, ruff, ty with every rule an error, pytest, and pydantic-settings as the only source of configuration and CLI flags. APIs and HTTP calls follow the async-http skill (async FastAPI, httpx2). Also use when adding a dependency, a config setting or a CLI flag, or when bumping the version. A new project also gets CI with zizmor and the repo's Actions security settings, through the ci-checks skill.
---

# Python project setup

The stack: **uv** (environments, dependencies, lockfile, running tools), **hatchling** (build backend), **hatch** (version from a file), **src layout**, **ruff** (lint and format), **ty** (type checker, every rule an error), **pytest**, and **pydantic-settings** as the only way configuration gets in, CLI flags included. Templates are in `${CLAUDE_PLUGIN_ROOT}/skills/python-project-setup/templates/`.

## 0. Read the project first

For an existing project, read `pyproject.toml`, `uv.lock` (is it there?), `.python-version`, the project's `CLAUDE.md` and any existing config module. Keep what the project already decided; change only what the user asked for. List any other changes you'd suggest, keeping only ones that fit how the project is already built, and say which you recommend and why.

## 1. New project

```bash
uv init --package --build-backend hatch <project-name>   # src/<pkg>/, [project.scripts], hatchling
cd <project-name>
uv add pydantic-settings structlog
uv add --dev pytest ruff ty             # + pytest-bdd if the project uses Gherkin
```

If the project serves an API or makes HTTP calls, also follow the `async-http` skill (`${CLAUDE_PLUGIN_ROOT}/skills/async-http/SKILL.md`): async FastAPI and `httpx2.AsyncClient`, never `requests` or `httpx` (`uv add "fastapi[standard]" httpx2`, `uv add --dev asgi-lifespan`).

Then merge `templates/pyproject-template.toml` into the generated `pyproject.toml` (replace `yourpkg`), and:

- Create `src/<pkg>/__about__.py` with `__version__ = "0.1.0"`, delete the static `version` line, and add `dynamic = ["version"]` plus `[tool.hatch.version] path = "src/<pkg>/__about__.py"`.
- Add `src/<pkg>/settings.py` from `templates/settings.py` and `src/<pkg>/cli.py` from `templates/cli.py`; point `[project.scripts]` at `<pkg>.cli:main`.
- `.gitignore`: start from GitHub's Python template and make sure `.env`, `.env.*` and `.venv/` are in it. Commit `uv.lock`.
- Create `tests/` (with `__init__.py` if tests import each other, e.g. `tests.fakes`).

## 2. Dependencies

- Runtime: `uv add <pkg>`. Dev tools: `uv add --dev <pkg>` (goes to `[dependency-groups] dev`). Never edit versions by hand and never `pip install` into the venv.
- Run everything through uv so the locked versions are used: `uv run pytest`, `uv run ty check`, `uv run ruff check .`.
- After pulling changes: `uv sync`. In CI: `uv sync --locked` so a stale lockfile fails.

## 3. Versioning

The version lives in `src/<pkg>/__about__.py`; hatchling reads it at build time.

- Bump with hatch: `uvx hatch version patch|minor|major` (or `uvx hatch version 1.2.0`).
- `uv version --bump` does **not** work here: uv can't get or set a dynamic version.
- Read it at runtime with `importlib.metadata.version("<project-name>")` or import `__version__`.

## 4. Configuration: pydantic-settings only

- **One `Settings` class** in `src/<pkg>/settings.py`. It is the only code that reads environment variables, `.env`, the TOML config or CLI flags. Ruff's `TID251` ban (in the template) fails any `os.environ` / `os.getenv` elsewhere.
- **Priority** (highest first, as in the template): CLI flags → environment variables (`<PREFIX>_<FIELD>`, nested with `__`) → `.env` → checked-in TOML file → secrets directory → field defaults.
- Every field gets a type, a safe default and a `description`. Use `Literal[...]` for fixed choices (adapter names), nested `BaseModel`s for groups, `SecretStr` for keys and tokens (never logged; read with `.get_secret_value()`), and `extra="forbid"` so typos fail at startup.
- **Build `Settings` once,** in the composition root or the CLI, and pass it (or the pieces) down. Nothing else instantiates it.
- **CLI:** the top-level CLI class subclasses `Settings` and declares subcommands with `CliSubCommand[...]`; `CliApp.run(Cli)` parses flags. So every setting is a flag (`--store.timeout-s 3`) with the same name as its env var, and there's no second argument parser. Subcommand-only options live on the subcommand model.
- Adding a setting: add the field, add it to the example TOML or `.env.example` if the project has one, and test that a bad value fails validation.

## 5. Ruff and ty

- Ruff: keep the project's rule selection; the template adds import sorting (`I`), bugbear (`B`), pyupgrade (`UP`) and the config ban (`TID251`). Format with `ruff format`; don't hand-format.
- ty on `src` and `tests` with `[tool.ty.rules] all = "error"`, plus the strict `[tool.ty.analysis]` options in the template. ty is young and its options change between releases: check https://docs.astral.sh/ty/reference/configuration/ for the current ones, and run `uv run ty check` to confirm it accepts them. Never add mypy.
- Fix types rather than silencing them. If an ignore is unavoidable, use `# ty: ignore[rule]` with the rule name and a reason. The template sets `respect-type-ignore-comments = false`, so `# type: ignore` does nothing.
- With `all = "error"`, an override of a library method needs `@override` (`from typing import override`, as `settings_customise_sources` does in the template), or `missing-override-decorator` fails the run.
- ty doesn't require annotations, so annotate public functions, fixtures and test functions (`-> None`) yourself.
- OpenTelemetry is an optional import in the logging template. The template's `allowed-unresolved-imports = ["opentelemetry.**"]` keeps ty quiet when it isn't installed.

## 6. Check before you finish

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run ty check
uv run pytest
uv build            # proves hatchling finds the package and the version
uv run <project-name> --help
```

While you work, the plugin's hooks run `ruff`, `ty` and the edited module's tests after each Python edit, and ask for an `ai-code-validator` review before finishing when Python files changed (`ai-code-test-gaps` skill, "The plugin's hooks"). They use the tools installed in the project's `.venv`, so `uv sync` first. They are on by default; to turn them off in one repo, add `{"env": {"PYTHON_DEV_TOOLKIT_HOOKS": "off"}}` to its `.claude/settings.json` or `.claude/settings.local.json`.

## 7. CI and repository security

Every new project gets CI before it's called done. Apply the `ci-checks` skill (`${CLAUDE_PLUGIN_ROOT}/skills/ci-checks/SKILL.md`): it adds ruff, git-secrets and zizmor, the GitHub Actions security linter, to `.github/workflows/checks.yml`.

When the project gets a GitHub repository, or you get access to an existing repository for the first time, also follow ci-checks' "New repo security settings": a read-only workflow token and approval for fork pull request runs. Set them with `gh` where you have admin rights; otherwise put them on the user's to-do list for that repo as an explicit item, with the Settings path from that section.

Checklist for a new repo:

- [ ] `.github/workflows/checks.yml` from the ci-checks template, with the `zizmor` job
- [ ] Workflow permissions read-only, and Actions can't approve pull requests
- [ ] Approval required for fork pull request workflows from outside contributors
- [ ] Checks pass on the first push
