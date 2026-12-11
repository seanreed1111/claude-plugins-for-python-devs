---
name: ci-checks
description: Use when adding or changing the GitHub Actions checks of a Python repository - ruff lint and format, and a git-secrets scan of files and history - on every pull request and every push to main. Also use when updating pinned action versions, adding a secret pattern, or a check fails in CI but not locally.
---

# CI checks: ruff and git-secrets

Templates: `${CLAUDE_PLUGIN_ROOT}/skills/ci-checks/templates/checks.yml` and `.../templates/git-secrets-setup.sh`.

## 0. Read the project first

- `.github/workflows/`: is there already a workflow that runs ruff or scans for secrets? Extend it rather than adding a second one.
- `pyproject.toml` and `uv.lock`: the project's ruff version and config. CI must run the same ruff as `uv run ruff`.
- The project's `CLAUDE.md` for its check commands and any required status check names.

## 1. Add the checks

1. Copy `templates/checks.yml` to `.github/workflows/checks.yml`.
2. Copy `templates/git-secrets-setup.sh` to `scripts/git-secrets-setup.sh` and make it executable (`chmod +x`; git keeps the bit).
3. **Ruff version:** the template reads it from `uv.lock` (`version-file: uv.lock`). Without a uv lockfile, set `version: "x.y.z"` to the version in the project's dev dependencies instead. Unpinned, ruff-action reads `pyproject.toml` and falls back to the latest release, which can break CI on a new ruff release.
4. **Secret patterns:** keep the generic ones and add the token formats of services the project uses. Patterns are POSIX extended regexes with no spaces.
5. Run both checks locally before pushing:
   ```bash
   uv run ruff check . && uv run ruff format --check .
   ./scripts/git-secrets-setup.sh && git secrets --scan && git secrets --scan-history
   ```
   `git secrets --install` also adds commit hooks to your clone, so a secret is caught before it's committed.

## 2. Rules the template follows (keep them when editing)

- **Triggers:** `pull_request` (every PR, any base) and `push` to `main` (catches direct pushes and merge results).
- **Least privilege:** `permissions: contents: read` at the top, and `persist-credentials: false` on checkout so the token isn't left in `.git/config`.
- **Pinned actions:** every `uses:` is a full 40-character commit SHA with the release tag in a comment. Tags can be moved; SHAs can't.
- **Pinned tools:** git-secrets is cloned and checked out at a fixed commit; ruff comes from the lockfile.
- **History scan** needs `fetch-depth: 0`.
- Lint errors show inline on the PR through `--output-format=github`.

## 3. Updating a pinned action

1. Find the release you want on the action's Releases page.
2. Resolve the tag to a commit: `git ls-remote https://github.com/<owner>/<action> refs/tags/<tag> 'refs/tags/<tag>^{}'`. If two lines come back, the tag is annotated: use the `^{}` line, which is the commit.
3. Replace the SHA and the comment together, read the release notes for breaking input changes, and let the PR run the workflow.

## 4. Make the checks required

The checks only block merges if `main` requires them. In the repository's settings (Branches or Rulesets), require the status checks `ruff` and `git-secrets` (the job names) before merging. That's a repository setting the owner changes; suggest it rather than doing it.

## 5. When CI fails but local passes

- **ruff:** a different ruff version (check the version line in the job log against `uv run ruff --version`), or files excluded locally by a path the CI `src` doesn't share.
- **git-secrets --scan-history:** the secret is in an old commit. Removing it from the latest commit isn't enough: rotate the secret first, then decide with the owner whether to rewrite history. Never rewrite shared history without asking.
- A false positive: tighten the pattern, or add an allowed pattern with `git config --add secrets.allowed '<regex>'` in the setup script, with a comment saying why.
