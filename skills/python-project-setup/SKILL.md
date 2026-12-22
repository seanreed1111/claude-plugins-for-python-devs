---
name: python-project-setup
description: Use when creating a new Python project or bringing an existing one onto the standard toolchain - uv, hatchling as build backend, hatch for versioning, src layout, ruff, ty with every rule an error, pytest, and pydantic-settings as the only source of configuration and CLI flags. APIs and HTTP calls follow the async-http skill (async FastAPI, httpx2). Also use when adding a dependency, a config setting or a CLI flag, or when bumping the version. A new project also gets CI with zizmor and the repo's Actions security settings, through the ci-checks skill, a README written for hiring managers first, from the README template, and Beads issue tracking (the beads-setup skill installs `bd` when it's missing).
---

# Python project setup

The stack: **uv** (environments, dependencies, lockfile, running tools), **hatchling** (build backend), **hatch** (version from a file), **src layout** with tests beside the code, **ruff** (lint and format), **ty** (type checker, every rule an error), **pytest**, and **pydantic-settings** as the only way configuration gets in, CLI flags included. Templates are in `${CLAUDE_PLUGIN_ROOT}/skills/python-project-setup/templates/`.

Versions this skill was checked against (PyPI, 22 December 2026):

| Package | Version | Role |
|---|---|---|
| `uv` | 0.14.0 | Environments, dependencies, lockfile, running tools |
| `hatchling` | 1.33.0 | Build backend; reads the version from `__about__.py` |
| `hatch` | 1.18.2 | Bumps the version (`uvx hatch version`) |
| `ruff` | 0.17.8 | Lint and format |
| `ty` | 1.5.0 | Type checker, every rule an error |
| `pytest` | 9.2.0 | Test runner |
| `pydantic-settings` | 2.16.4 | The only source of configuration; 2.16.0 or newer for `env_file_depth` |
| `structlog` | 26.1.0 | Logging (`structlog-errors` skill) |

## 0. Read the project first

For an existing project, read `pyproject.toml`, `uv.lock` (is it there?), `.python-version`, the project's `CLAUDE.md` and any existing config module. Keep what the project already decided; change only what the user asked for. List any other changes you'd suggest, keeping only ones that fit how the project is already built, and say which you recommend and why.

For an existing project, never replace `pyproject.toml`: copy from the template only the `[tool.*]` tables the change needs, and keep the project's own values where they differ.

## 1. New project

Do these steps in order; each ends with how to check it.

1. **Create the project.**
   ```bash
   uv init --package --build-backend hatch <project-name>   # src/<pkg>/, [project.scripts], hatchling
   cd <project-name>
   ```
   Check: `src/<pkg>/__init__.py` and `pyproject.toml` exist.
2. **Replace `pyproject.toml` and add the version file, before any `uv add`.** Right after `uv init`, replace the generated `pyproject.toml` with `templates/pyproject-template.toml` (keep the `authors` line uv wrote, if any), replacing `yourpkg` with the import package and `project-name` with the project name. Create `src/<pkg>/__about__.py` with `__version__ = "0.1.0"`. The template reads the version from that file (`dynamic = ["version"]`, `[tool.hatch.version]`), and `uv add` locks and installs the project, which needs the version, so the file must exist first. Check: `grep -c '"os.putenv".msg' pyproject.toml` prints 1, and `src/<pkg>/__about__.py` exists.
3. **Add the dependencies.** Then run the `uv add` commands, which fill in the dependencies at current versions:
   ```bash
   uv add "pydantic-settings>=2.16.0" structlog
   uv add --dev pytest ruff ty             # + pytest-bdd only if the user asks for it (Gherkin features bind to plain pytest by default)
   ```
   Check: `[project] dependencies` and `[dependency-groups] dev` list them, and `uv.lock` exists.
4. **APIs and HTTP calls.** If the project serves an API or makes HTTP calls, also follow the `async-http` skill (`${CLAUDE_PLUGIN_ROOT}/skills/async-http/SKILL.md`): async FastAPI and `httpx2.AsyncClient`, never `requests` or `httpx` (`uv add "fastapi[standard]" httpx2`, `uv add --dev asgi-lifespan`). Check: no `requests` or `httpx` in `pyproject.toml`.
5. **Settings and CLI.** Add `src/<pkg>/settings.py` from `templates/settings.py` and `src/<pkg>/cli.py` from `templates/cli.py`, replacing `yourpkg` and `YOURPKG_`. The template already points `[project.scripts]` at `<pkg>.cli:main`. Check: `uv run <project-name> --help` prints the flags.
6. **`.gitignore`.** Copy `templates/gitignore-template` to `.gitignore`. It covers Python build output, virtual environments and tool caches, `.env` files and key files (but not `.env.example`), the Beads/Dolt files that `bd init` adds, editors, and macOS, Windows and Linux junk files. If `bd init` already appended its block, don't paste the Beads section twice. Commit `uv.lock`; never ignore it. Check: `git check-ignore .venv` prints `.venv` and `git check-ignore uv.lock` prints nothing.
7. **LICENSE.** Add `LICENSE` from `templates/LICENSE-MIT`, filling in the year and the holder, unless the user names another license. Check: `LICENSE` exists with no `<year>` or `<copyright holder>` left in it.
8. **README.** Write `README.md` from `templates/README-template.md`, for hiring managers first and developers second, in this order: (1) the title and one plain sentence on what the project does and for whom; (2) "Why this exists", one or two short paragraphs on the problem it solves, readable by a non-engineer; (3) "Tech stack at a glance", the key technologies with versions (from `uv.lock`) and a few words each on why they were chosen; (4) then how it works (brief, diagram optional), setup and usage commands, testing and CI, and the license. Sections 1 to 3 make the intent and the problem clear on the first screen. Every claim matches the code, with no hype, and features still in progress are labeled. When you update an existing project's README, keep it to the same order. Check: the first screen answers what it is, why it exists and what it's built with, and the License section links the `LICENSE` file from step 7.
9. **Beads.** Track the project's planned steps in beads (`bd`), as the standing rule says. If `bd --version` fails, install `bd` first with the `beads-setup` skill (`${CLAUDE_PLUGIN_ROOT}/skills/beads-setup/SKILL.md`), which has the commands for each OS. If `bd` works and the folder is a git repository without `.beads/`, ask the user before running `bd init --non-interactive --skip-agents`; wait for a yes. Then file one issue per step with dependencies. Never touch the beads configuration or its git hooks path, and never run `bd init` again in a folder that has `.beads/`. `bd init` appends the Beads block to `.gitignore`, which the template already contains. Check: `bd ready` lists the filed issues.
10. **The first test folder.** Tests live next to the code they test, inside the package: for `src/<pkg>/core/`, plain pytest goes in `src/<pkg>/core/tests/test_*.py`, and feature files in `core/tests/features/*.feature` with their plain pytest modules beside that folder (the default, `features-with-plain-pytest`). Only in a project that uses pytest-bdd: `core/tests/bdd/test_*.py` with `core/tests/bdd/features/*.feature` and `core/tests/bdd/steps/*_steps.py`. Make every `tests/`, `bdd/` and `steps/` folder a package (`__init__.py`) so test modules get full names and import absolutely. `testpaths = ["src"]` (in the template) auto-discovers all of it. Support shared by several packages (fakes, builders, common steps, features that span packages) goes in the lowest package that contains all its users, usually `src/<pkg>/tests/`. A `tests/` folder is created next to each package when it gets its first test; there is no top-level `tests/`. Start with `src/<pkg>/tests/test_settings.py` from `templates/test_settings.py` (section 4). Every import names the installed package from the src layout (`from <pkg>.core.models import X`). No relative imports (ruff `TID252`), no `sys.path` edits, no running a module by file path (`python -m` or the console script instead). https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/ explains why. Check: `uv run pytest` collects and passes the settings tests.
11. **Editable install.** The project is installed into `.venv` as an editable package by `uv sync` (the template's `[tool.uv] package = true` makes that explicit). Run `uv sync`. Check with `uv pip show <pkg>` ("Editable project location") and `uv run python -c "import <pkg>; print(<pkg>.__file__)"` (must print a path under `src/`).
12. **Build.** Tests are not shipped: the template's hatch `exclude = ["**/tests"]` removes them from the wheel and the sdist. Run `uv build`. Check: list the wheel (`unzip -l dist/*.whl`) and confirm it has no `tests/` folders.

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

Rules at a glance (the paragraphs below are the detail):

- One `Settings` class, in `src/<pkg>/settings.py`.
- No `os.environ`, `os.getenv`, `os.putenv` or `load_dotenv` anywhere else.
- Build it once at startup and pass it down.
- A two-value setting is a `bool` named for what `true` means.
- Keys and tokens are `SecretStr`.
- Tests pass `Settings(...)` arguments.

- **One `Settings` class** in `src/<pkg>/settings.py`, as the standing rule says. It is the only code that reads environment variables, `.env`, the TOML config or CLI flags, and it reads them through pydantic-settings' own sources, never by hand. No code anywhere reads or sets the environment: no `os.environ` (`.get`, `[...]`, assignment, `.setdefault`, `.update`, `.pop`), `os.getenv`, `os.putenv`, `os.unsetenv`, `os.environb`, `os.getenvb`, or `python-dotenv`'s `load_dotenv` (pydantic-settings reads `.env` itself). Ruff's `TID251` ban (in the template) fails all of them outside `settings.py`. Don't set an environment variable to hand a value to your own code; pass it from `Settings`. When a library is configured by environment variables, pass the value from `Settings` as an argument where the library takes one; where it reads only the environment (some SDKs do), leave that variable to the library and never set it from code. A child process inherits the environment untouched (leave `env=` out) and gets values from `Settings` as arguments.
- **Priority** (highest first, as in the template; always keep this waterfall): CLI flags → real environment variables (`<PREFIX>_<FIELD>`, nested with `__`) → the nearest `.env` → arguments passed to `Settings(...)` in code → checked-in TOML file → secrets directory → field defaults. A value in `.env` always beats a value passed in code. The real environment stays above `.env` so a secret store or CI wins over a stale file.
- **`.env` is searched upward with pydantic-settings' native `env_file_depth`,** not custom code: `env_file=".env"` plus `env_file_depth=DOTENV_SEARCH_DEPTH` (100) look in the current directory, then its parent, then the parent's parent, one at a time. The nearest file wins and files are never merged. A missing `.env` is fine. An empty value counts as unset (`env_ignore_empty`), and the file is read as `utf-8-sig` so a Windows BOM doesn't hide the first key. An unreadable or non-UTF-8 `.env` fails at startup with the library's own error, which doesn't name the file, so when that happens look in the parent folders. Two limits to know: the TOML file is read from the current directory only, and an upward search can pick up an unrelated `.env` (in `~` or a shared parent), so keep the depth only as high as you need. Needs `pydantic-settings>=2.16.0` (the first release with `env_file_depth`; on older releases the key is silently ignored and the upward search quietly stops working), which the `uv add` line in section 1 sets. Keep `.env` out of the order's tail: `dotenv_settings` must sit above `init_settings` in `settings_customise_sources`.
- **Adjusting the waterfall** uses only native features: `settings_customise_sources` (order, add or drop sources; first wins), `env_file` as a tuple (later files override earlier), `env_file_depth` and `pyproject_toml_depth` (upward search), `_env_file=` and `_secrets_dir=` at construction (per instance, handy in tests), the extra file sources (TOML, YAML, JSON, `pyproject.toml`, nested secrets, AWS, Azure, GCP), and a custom `PydanticBaseSettingsSource` for anything else. Set `PYDANTIC_SETTINGS_DEBUG=1` and enable DEBUG logging to see which source gave each value; the output can contain secret values, so use it only locally and never paste it into a ticket or chat.
- Every field gets a type, a safe default and a `description`. Use `Literal[...]` for fixed choices (adapter names), nested `BaseModel`s for groups, `SecretStr` for keys and tokens (never logged; read with `.get_secret_value()`), and `extra="ignore"` (not `"forbid"`: a shared `.env` holds other tools' keys and would fail startup; the cost is that a typo in a variable name is silently ignored, so check names against the fields).
- **A setting with only two possible values is a `bool`,** named so it reads as a true sentence when it is `true`, and only `true` or `false` reaches the config. For a state or mode the form is `<field>_is_<value>`: if the choices are `horizontal` and `vertical`, the field is `layout_is_horizontal: bool` and the env var `YOURPKG_LAYOUT_IS_HORIZONTAL=true`, not `YOURPKG_LAYOUT=horizontal`, and an on/off switch is `<thing>_is_on`. Use another verb where it reads better: `has_`, `uses_`, `allows_`, `requires_`, `skips_`, `sends_` or `logs_`, `causes_` (`cache_uses_redis`, `login_requires_mfa`, `ci_skips_slow_tests`, `warning_causes_fail`). Make `false` the safe default where you can, and never name it as a negative (`disable_`, `no_`). Code branches on the bool and never compares strings. A choice that can grow past two values, like an adapter name, stays a `Literal[...]` even while it has two.
- **Build `Settings` once, at startup,** in the composition root or the CLI, and pass it (or the pieces) down. Nothing else instantiates it, and nothing reads it through a module-level global or a cached `get_settings()` called from deep in the code. In a FastAPI app, build it in a lifespan dependency (`Depends(app_settings, scope="lifespan")`, as in the `async-http` template), so it runs once at startup and tests replace it with `app.dependency_overrides`. Tests of other code pass a `Settings(...)` built with arguments; only the settings module's own tests set environment variables, with `monkeypatch.setenv`, which puts the old values back.
- **CLI:** the top-level CLI class subclasses `Settings` and declares subcommands with `CliSubCommand[...]`; `CliApp.run(Cli)` parses flags. So every setting is a flag (`--store.timeout-s 3`) with the same name as its env var, and there's no second argument parser. Subcommand-only options live on the subcommand model.
- Adding a setting: add the field, add it to the example TOML or `.env.example` if the project has one, and test that a bad value fails validation.
- **Test the waterfall,** and keep tests off the developer's real files: a fixture that `chdir`s to `tmp_path` and sets `env_file_depth` to 0 for every test (patch `Settings.model_config`), so a stray `.env` in an ancestor can't leak in; tests of the upward search raise the depth again. Cover `.env` beating a code argument, the real environment beating `.env`, an `.env` found in a parent, the nearest file winning without merging, the depth limit, a missing file, an empty value, and a non-UTF-8 file. `templates/test_settings.py` has one test for each; copy it to `src/<pkg>/tests/test_settings.py`.

## 5. Ruff and ty

- Ruff and ty look at first-party code only (`src/`): the template sets ruff's `include`/`src`/`known-first-party` and ty's `[tool.ty.src] include = ["src"]`. Third-party code is resolved from `.venv` and never checked.
- Ruff: keep the project's rule selection; the template adds import sorting (`I`), bugbear (`B`), pyupgrade (`UP`), the config ban (`TID251`), the relative-import ban (`TID252`), boolean traps (`FBT`: a `bool` parameter callers can pass positionally, so make it keyword-only with `*` or use a `Literal`; test files skip `FBT001`/`FBT002` because pytest passes parameters by keyword) and commented-out code (`ERA001`; git keeps the old version). Format with `ruff format`; don't hand-format.
- ty on `src` (tests are under it) with `[tool.ty.rules] all = "error"`, plus the strict `[tool.ty.analysis]` options in the template. ty is young and its options change between releases: check https://docs.astral.sh/ty/reference/configuration/ for the current ones, and run `uv run ty check` to confirm it accepts them. Never add mypy.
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
uv build            # proves hatchling finds the package and the version; list the wheel: no tests/ folders in it
uv run <project-name> --help
```

While you work, the plugin's hooks run `ruff`, `ty` and the edited module's tests after each Python edit, and ask for an `ai-code-validator` review before finishing when Python files changed (`ai-code-test-gaps` skill, "The plugin's hooks"). They use the tools installed in the project's `.venv`, so `uv sync` first. They are on by default; to turn them off in one repo, add `{"env": {"PYTHON_DEV_TOOLKIT_HOOKS_IS_ON": "false"}}` to its `.claude/settings.json` or `.claude/settings.local.json`.

## 7. CI and repository security

Every new project gets CI before it's called done. Apply the `ci-checks` skill (`${CLAUDE_PLUGIN_ROOT}/skills/ci-checks/SKILL.md`): it adds ruff, gitleaks (with `.gitleaks.toml`, so fake test secrets containing `FAKEFAKEFAKE` pass) and zizmor, the GitHub Actions security linter, to `.github/workflows/checks.yml`.

When the project gets a GitHub repository, or you get access to an existing repository for the first time, also follow ci-checks' "New repo security settings": a read-only workflow token and approval for fork pull request runs. Set them with `gh` where you have admin rights; otherwise end your report with a checklist item naming the repository and both settings, with the Settings path from that section.

Checklist for a new repo:

- [ ] `.github/workflows/checks.yml` from the ci-checks template, with the `zizmor` job
- [ ] `LICENSE` from `templates/LICENSE-MIT` (unless the user named another license), and the README's License section links it
- [ ] Workflow permissions read-only, and Actions can't approve pull requests
- [ ] Approval required for fork pull request workflows from outside contributors
- [ ] `bd` installed, and `.beads/` set up with `bd init` after the user's yes (`beads-setup` skill)
- [ ] Checks pass on the first push
