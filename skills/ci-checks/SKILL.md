---
name: ci-checks
description: Use when adding or changing the GitHub Actions checks of a Python repository - ruff lint and format, a git-secrets scan of files and history, and a zizmor audit of the workflows themselves - on every pull request and every push to main. Also use when creating a GitHub repository or getting access to an existing one for the first time (add the checks and set the repo's Actions security settings), when updating pinned action versions, adding a secret pattern, a zizmor finding needs fixing, or a check fails in CI but not locally.
---

# CI checks: ruff, git-secrets and zizmor

Templates: `${CLAUDE_PLUGIN_ROOT}/skills/ci-checks/templates/checks.yml` and `.../templates/git-secrets-setup.sh`.

## 0. Read the project first

- `.github/workflows/`: is there already a workflow that runs ruff, scans for secrets or runs zizmor? Extend it rather than adding a second one. Note any other workflows: zizmor audits all of them, so their findings will fail the new job too.
- `pyproject.toml` and `uv.lock`: the project's ruff version and config. CI must run the same ruff as `uv run ruff`.
- The project's `CLAUDE.md` for its check commands and any required status check names.

## 1. Add the checks

1. Copy `templates/checks.yml` to `.github/workflows/checks.yml`.
2. Copy `templates/git-secrets-setup.sh` to `scripts/git-secrets-setup.sh` and make it executable (`chmod +x`; git keeps the bit).
3. **Ruff version:** the template reads it from `uv.lock` (`version-file: uv.lock`). Without a uv lockfile, set `version: "x.y.z"` to the version in the project's dev dependencies instead. Unpinned, ruff-action reads `pyproject.toml` and falls back to the latest release, which can break CI on a new ruff release.
4. **Secret patterns:** keep the generic ones and add the token formats of services the project uses. Patterns are POSIX extended regexes with no spaces.
5. **zizmor:** keep the `zizmor` job and its pinned `version`. It needs nothing per project unless the repo's other workflows have findings (section 3).
6. Run the checks locally before pushing:
   ```bash
   uv run ruff check . && uv run ruff format --check .
   ./scripts/git-secrets-setup.sh && git secrets --scan && git secrets --scan-history
   uvx zizmor@1.33.1 .   # same version as the job; add --offline to skip the GitHub API checks
   ```
   `git secrets --install` also adds commit hooks to your clone, so a secret is caught before it's committed.

## 2. Rules the template follows (keep them when editing)

- **Triggers:** `pull_request` (every PR, any base) and `push` to `main` (catches direct pushes and merge results).
- **Least privilege:** `permissions: contents: read` at the top, and `persist-credentials: false` on checkout so the token isn't left in `.git/config`.
- **Pinned actions:** every `uses:` is a full 40-character commit SHA with the release tag in a comment. Tags can be moved; SHAs can't.
- **Pinned tools:** git-secrets is cloned and checked out at a fixed commit; ruff comes from the lockfile; zizmor's `version` is set in the job (the action installs that release from hash-pinned wheels).
- **History scan** needs `fetch-depth: 0`.
- Lint errors show inline on the PR through `--output-format=github`; zizmor findings do too, through `annotations: true`.
- **zizmor fails the job:** `advanced-security: false` makes findings fail CI instead of only appearing in the Security tab, and spares the job the `security-events: write` permission that uploading would need.

## 3. zizmor: auditing the workflows themselves

ruff and git-secrets check the code; zizmor checks the CI that runs it. A workflow is code with the repository's token and secrets in reach, and a few common patterns hand those to whoever opens a pull request. zizmor reads every file in `.github/workflows` (and any `action.yml`) and fails on:

- **Dangerous triggers:** `pull_request_target` and `workflow_run` run with the base repo's secrets and a write token. Combined with checking out the PR's code, a fork can run anything with them. Use `pull_request`; if `pull_request_target` is truly needed, never check out or run the PR's code in it.
- **Template injection:** `${{ github.event.pull_request.title }}` and similar inside `run:` let attacker-controlled text become shell. Pass it through `env:` and quote the variable.
- **Unpinned actions:** a tag can be moved to new code; a SHA can't. Online audits also catch a SHA that isn't on the action's repo (an impostor commit) and actions with known advisories.
- **Credential persistence:** `actions/checkout` without `persist-credentials: false` leaves the token in `.git/config` for every later step.
- **Excessive permissions:** no top-level `permissions:` means the repo default, which can be write-all.
- Cache poisoning, risky `secrets: inherit`, insecure commands and more: https://docs.zizmor.sh/audits/

Fix a finding rather than suppressing it. If a pattern is deliberate and safe, suppress that one line with a `# zizmor: ignore[<audit>]` comment saying why, never the whole audit. The job uses the default `regular` persona; `--persona=pedantic` locally shows style findings (job names, `concurrency`) that aren't security issues.

## 4. New repo security settings

Do this for every repository you create, and for an existing one the first time you get access to it, together with adding the checks above. zizmor guards the workflow files; these two settings guard the repository itself, so a workflow that slips through still gets a read-only token and fork code doesn't run unreviewed. On a personal account they're per repo; an organization can set them once for all its repos.

1. **Read-only workflow token:** the default `GITHUB_TOKEN` gets read access only, and Actions can't approve pull requests. Workflows that need more ask for it in their own `permissions:` block.
2. **Approval for fork runs:** workflows from outside contributors' fork pull requests wait for a maintainer to approve them.

With `gh` (needs admin on the repo: a classic token with the `repo` scope, or a fine-grained token or GitHub App with Administration: write):

```bash
repo=OWNER/REPO
# 1. read-only GITHUB_TOKEN, no PR approvals from Actions
gh api -X PUT "repos/$repo/actions/permissions/workflow" \
  -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false

# 2. approval for fork PR workflows
if [ "$(gh api "repos/$repo" --jq .private)" = "false" ]; then
  gh api -X PUT "repos/$repo/actions/permissions/fork-pr-contributor-approval" \
    -f approval_policy=all_external_contributors
else  # private repos: fork PR workflows only run if allowed; keep them off, or require approval
  gh api -X PUT "repos/$repo/actions/permissions/fork-pr-workflows-private-repos" \
    -F run_workflows_from_fork_pull_requests=false
fi

# Confirm
gh api "repos/$repo/actions/permissions/workflow"
gh api "repos/$repo/actions/permissions/fork-pr-contributor-approval"   # public repos
```

Each `PUT` returns 204 on success. A 409 on the first means an owning organization fixes the setting; check that it's read-only there.

**If the commands can't run** (403 or 404: the token lacks admin rights, as GitHub App and most fine-grained tokens do, or there's no `gh`), don't work around it. Tell the user these settings are theirs to set, and put them on their to-do list for that repo as an explicit item, with the manual path:

- Settings > Actions > General > **Workflow permissions**: choose "Read repository contents and packages permissions", untick "Allow GitHub Actions to create and approve pull requests", Save.
- Same page, **Approval for running fork pull request workflows from contributors**: choose "Require approval for all external contributors", Save. On a private repo, the section is **Fork pull request workflows in private repositories**: leave "Run workflows from fork pull requests" off, or turn on "Require approval for fork pull request workflows".

Don't report the repo as set up until both are done or on the user's list.

## 5. Updating a pinned action

1. Find the release you want on the action's Releases page.
2. Resolve the tag to a commit: `git ls-remote https://github.com/<owner>/<action> refs/tags/<tag> 'refs/tags/<tag>^{}'`. If two lines come back, the tag is annotated: use the `^{}` line, which is the commit.
3. Replace the SHA and the comment together, read the release notes for breaking input changes, and let the PR run the workflow.

## 6. Make the checks required

The checks only block merges if `main` requires them. In the repository's settings (Branches or Rulesets), require the status checks `ruff`, `git-secrets` and `zizmor` (the job names) before merging. That's a repository setting the owner changes; suggest it rather than doing it.

## 7. When CI fails but local passes

- **ruff:** a different ruff version (check the version line in the job log against `uv run ruff --version`), or files excluded locally by a path the CI `src` doesn't share.
- **git-secrets --scan-history:** the secret is in an old commit. Removing it from the latest commit isn't enough: rotate the secret first, then decide with the owner whether to rewrite history. Never rewrite shared history without asking.
- A false positive: tighten the pattern, or add an allowed pattern with `git config --add secrets.allowed '<regex>'` in the setup script, with a comment saying why.
- **zizmor:** online audits (impostor commits, known-vulnerable actions, a tag comment that doesn't match its SHA) only run in CI, where the token is; run `uvx zizmor@1.33.1 .` with `GH_TOKEN` set to reproduce them. When bumping zizmor, use a version the pinned zizmor-action knows (it lists them under `support/locks/`), or bump the action too.
