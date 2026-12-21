"""Tests that run the real gitleaks with the ci-checks template's config (skills/ci-checks/templates/gitleaks.toml).

They prove the FAKEFAKEFAKE allowlist is narrow: a fake secret that contains FAKEFAKEFAKE passes, and
a realistic secret without it, of every kind the old git-secrets patterns covered, still fails. Every
secret is made at run time from random characters, so none sits in this file for a scanner to find.

They need gitleaks 8.30.1 on PATH and are skipped without it, unless CI_REQUIRES_GITLEAKS=true (the
secret-scan CI job), where a missing gitleaks fails them. Standard library only:

    python3 -m unittest tests.test_gitleaks_config -v
"""

from __future__ import annotations

import json
import os
import random
import shutil
import string
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "hooks" / "gate.py"
TEMPLATE = ROOT / "skills" / "ci-checks" / "templates" / "gitleaks.toml"
GITLEAKS = shutil.which("gitleaks")
REQUIRED = os.environ.get("CI_REQUIRES_GITLEAKS", "").strip().lower() == "true"
FAKE = "FAKEFAKEFAKE"

ALNUM = string.ascii_letters + string.digits
rng = random.Random(20261218)


def rand(n: int, alphabet: str = ALNUM) -> str:
    return "".join(rng.choice(alphabet) for _ in range(n))


Q = '"'  # written as {Q} below, so no secret-shaped literal sits in this file


def realistic() -> dict[str, tuple[str, str]]:
    """file name -> (contents, the rule that must catch it): the old git-secrets patterns, then the
    extra rules in the template for what gitleaks' defaults let through."""
    pem_body = "\n".join(rand(64, ALNUM + "+/") for _ in range(8))
    begin, end = "-----BEGIN RSA PRIVATE", "-----END RSA PRIVATE"
    hexd = "0123456789abcdef"
    return {
        # gitleaks' default rules, one for each git-secrets pattern
        "github.py": (f"TOKEN = {Q}ghp_{rand(36)}{Q}\n", "github-pat"),
        "aws.py": (
            f"AWS_ACCESS_KEY_ID = {Q}AKIA{rand(16, string.ascii_uppercase + '234567')}{Q}\n",
            "aws-access-token",
        ),
        "slack.py": (
            f"SLACK = {Q}xoxb-{rand(11, string.digits)}-{rand(12, string.digits)}-{rand(24)}{Q}\n",
            "slack-bot-token",
        ),
        "google.py": (f"KEY = {Q}AIza{rand(35)}{Q}\n", "gcp-api-key"),
        "anthropic.py": (
            f"ANTHROPIC_API_KEY = {Q}sk-ant-api03-{rand(93, ALNUM + '_-')}AA{Q}\n",
            "anthropic-api-key",
        ),
        "pem.py": (
            f"KEY = {Q * 3}{begin} KEY-----\n{pem_body}\n{end} KEY-----{Q * 3}\n",
            "private-key",
        ),
        "generic.py": (f"api_key = {Q}{rand(32)}{Q}\n", "generic-api-key"),
        "aws_secret.py": (
            f"aws_secret_access_key = {Q}{rand(40, ALNUM + '+/')}{Q}\n",
            "generic-api-key",
        ),
        # the template's extra rules
        "mistral_prefixed.py": (
            f"client = Mistral(api_key={Q}mstrl-{rand(32)}{Q})\n",
            "mistral-api-key",
        ),
        "mistral_prefixed2.py": (
            f"KEY = {Q}mistral_{rand(40)}{Q}\n",
            "mistral-api-key",
        ),
        # a prefix followed by exactly 20 characters is enough, with no key word nearby
        "mstrl_20.py": (f"X = {Q}mstrl_{rand(20)}{Q}\n", "mistral-api-key"),
        "mstral_20.py": (f"X = {Q}mstral-{rand(20)}{Q}\n", "mistral-api-key"),
        "mistral_20.py": (f"X = {Q}mistral{rand(20)}{Q}\n", "mistral-api-key"),
        "mistral_env.env": (f"MISTRAL={rand(32)}\n", "mistral-api-key-assignment"),
        "mistral_yaml.yaml": (
            f"mistral:\n  key: x\nmistral_token: {rand(32)}\n",
            "mistral-api-key-assignment",
        ),
        "mistral_environ.py": (
            f"os.environ[{Q}MSTRL_KEY{Q}] = {Q}{rand(32)}{Q}\n",
            "mistral-api-key-assignment",
        ),
        "deepseek.py": (f"KEY = {Q}sk-{rand(32, hexd)}{Q}\n", "sk-prefixed-api-key"),
        "openrouter.py": (
            f"KEY = {Q}sk-or-v1-{rand(64, hexd)}{Q}\n",
            "sk-prefixed-api-key",
        ),
        "langfuse.py": (
            f"LANGFUSE_SK = {Q}sk-lf-{rand(8, hexd)}-{rand(4, hexd)}-{rand(12, hexd)}{Q}\n",
            "sk-prefixed-api-key",
        ),
        "groq.py": (f"KEY = {Q}gsk_{rand(52)}{Q}\n", "groq-api-key"),
        "xai.py": (f"KEY = {Q}xai-{rand(80)}{Q}\n", "xai-api-key"),
        "replicate.py": (f"KEY = {Q}r8_{rand(37)}{Q}\n", "replicate-api-token"),
        "langsmith.py": (
            f"KEY = {Q}lsv2_pt_{rand(32, hexd)}_{rand(10, hexd)}{Q}\n",
            "langsmith-api-key",
        ),
        "tavily.py": (f"KEY = {Q}tvly-dev-{rand(32)}{Q}\n", "tavily-api-key"),
        "pinecone.py": (f"KEY = {Q}pcsk_{rand(6)}_{rand(60)}{Q}\n", "pinecone-api-key"),
        "fireworks.py": (f"KEY = {Q}fw_{rand(24)}{Q}\n", "fireworks-api-key"),
        "dburl.py": (
            f"DATABASE_URL = {Q}postgresql+asyncpg://app:{rand(16)}@db.internal:5432/app{Q}\n",
            "connection-url-password",
        ),
        "azure.py": (
            f"CONN = {Q}DefaultEndpointsProtocol=https;AccountName=x;AccountKey={rand(86, ALNUM + '+/')}=={Q}\n",
            "azure-storage-account-key",
        ),
        "password.py": (f"db_password = {Q}Summer2024!{Q}\n", "password-assignment"),
        "password.json": (
            f"{Q}password{Q}: {Q}letmein-admin{Q}\n",
            "password-assignment",
        ),
        # shaped like a Claude Code beta name: that allowlist covers generic-api-key only
        "password_dated.py": (
            f"db_password = {Q}letmein-admin-2025-05-14{Q}\n",
            "password-assignment",
        ),
    }


def fakes() -> dict[str, str]:
    """The same shapes with FAKEFAKEFAKE in the value, as the standing rule asks."""
    hexd = "0123456789abcdef"
    return {
        "github.py": f"TOKEN = {Q}ghp_{FAKE}{rand(24)}{Q}\n",
        "aws.py": f"AWS_ACCESS_KEY_ID = {Q}AKIA{FAKE}2345{Q}\n",
        "google.py": f"KEY = {Q}AIza{FAKE}{rand(23)}{Q}\n",
        "anthropic.py": f"ANTHROPIC_API_KEY = {Q}sk-ant-api03-{FAKE}{rand(81)}AA{Q}\n",
        "generic.py": f"api_key = {Q}{FAKE}{rand(20)}{Q}\n",
        "mistral_prefixed.py": f"KEY = {Q}mstrl-{FAKE}{rand(20)}{Q}\n",
        "mstral_20.py": f"X = {Q}mstral-{FAKE}{rand(8)}{Q}\n",
        "mistral_20.py": f"X = {Q}mistral{FAKE}{rand(8)}{Q}\n",
        "mistral_env.env": f"MISTRAL={FAKE}{rand(20)}\n",
        "deepseek.py": f"KEY = {Q}sk-{FAKE}{rand(20, hexd)}{Q}\n",
        "openrouter.py": f"KEY = {Q}sk-or-v1-{FAKE}{rand(52, hexd)}{Q}\n",
        "groq.py": f"KEY = {Q}gsk_{FAKE}{rand(40)}{Q}\n",
        "xai.py": f"KEY = {Q}xai-{FAKE}{rand(68)}{Q}\n",
        "replicate.py": f"KEY = {Q}r8_{FAKE}{rand(25)}{Q}\n",
        "tavily.py": f"KEY = {Q}tvly-dev-{FAKE}{rand(20)}{Q}\n",
        "pinecone.py": f"KEY = {Q}pcsk_{FAKE}_{rand(50)}{Q}\n",
        "fireworks.py": f"KEY = {Q}fw_{FAKE}{rand(12)}{Q}\n",
        "dburl.py": f"DATABASE_URL = {Q}postgresql://app:{FAKE + '-pw'}@localhost:5432/app{Q}\n",
        "azure.py": (
            f"CONN = {Q}AccountName=x;AccountKey={FAKE}{rand(74, ALNUM + '+/')}=={Q}\n"
        ),
        "password.py": f"db_password = {Q}{FAKE}-db-password{Q}\n",
        "password.json": f"{Q}password{Q}: {Q}{FAKE}{Q}\n",
    }


def not_secrets() -> dict[str, str]:
    """Look-alikes the extra rules must leave alone, so they don't fire on ordinary code."""
    return {
        "models.py": f"MODEL = {Q}mistral-large-latest{Q}\nfrom mistralai import Mistral\n",
        "client.py": "mistral_client = Mistral(api_key=os.environ['MISTRAL_API_KEY'])\n",
        # fewer than 20 characters after a Mistral prefix isn't a key
        "mistral_short.py": (
            f"name = {Q}mstral-{rand(10)}{Q}\ntag = {Q}mstrl{rand(10)}{Q}\n"
            f"label = {Q}mistral_{rand(19)}{Q}\n"
        ),
        "env_ref.py": 'DATABASE_URL = "postgresql://app:${DB_PASSWORD}@localhost/app"\n',
        "doc_url.md": "Connect with `postgresql://user:password@localhost:5432/db`.\n",
        "placeholders.py": (
            f"password = {Q}changeme{Q}\npassword: {Q}<your-password>{Q}\n"
            f"password = os.environ[{Q}DB_PASSWORD{Q}]\n"
        ),
        "fields.py": f"password_field = {Q}{{field}}{Q}\npassword: SecretStr = Field(...)\n",
        # Claude Code anthropic-beta feature names in session transcripts
        "beta.json": f"{Q}betas{Q}: [{Q}oauth-2025-04-20{Q},{Q}interleaved-thinking-2025-05-14{Q}]\n",
    }


def scan_dir(folder: Path) -> list[dict]:
    assert GITLEAKS is not None
    report = folder.parent / "report.json"
    subprocess.run(
        [
            GITLEAKS,
            "dir",
            str(folder),
            "--config",
            str(TEMPLATE),
            "--no-banner",
            "--redact",
            "--exit-code",
            "0",
            "--report-format",
            "json",
            "--report-path",
            str(report),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return json.loads(report.read_text("utf-8"))


class NeedsGitleaks(unittest.TestCase):
    def setUp(self) -> None:
        if GITLEAKS is None:
            if REQUIRED:
                self.fail("CI_REQUIRES_GITLEAKS=true but gitleaks is not on PATH")
            self.skipTest("gitleaks is not on PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)


class FakeMarkerAllowlist(NeedsGitleaks):
    def write(self, files: dict[str, str]) -> Path:
        folder = self.tmp / "scan"
        folder.mkdir()
        for name, text in files.items():
            (folder / name).write_text(text, encoding="utf-8")
        return folder

    def test_realistic_secrets_without_the_marker_are_caught(self) -> None:
        cases = realistic()
        found = scan_dir(self.write({name: text for name, (text, _) in cases.items()}))
        rules: dict[str, set[str]] = {}
        for f in found:
            rules.setdefault(Path(f["File"]).name, set()).add(f["RuleID"])
        for name, (_, rule) in cases.items():
            # Another rule may catch it too (sk-prefixed-api-key also matches Anthropic keys).
            self.assertIn(rule, rules.get(name, set()), name)

    def test_fake_secrets_with_the_marker_pass(self) -> None:
        self.assertEqual(scan_dir(self.write(fakes())), [])

    def test_look_alikes_are_not_flagged(self) -> None:
        self.assertEqual(scan_dir(self.write(not_secrets())), [])

    def test_a_real_secret_beside_a_fake_on_one_line_is_still_caught(self) -> None:
        line = f"a = {Q}ghp_{FAKE}{rand(24)}{Q}; b = {Q}ghp_{rand(36)}{Q}\n"
        found = scan_dir(self.write({"mixed.py": line}))
        self.assertEqual(len(found), 1)
        self.assertGreater(found[0]["StartColumn"], line.index("b = "))

    def test_the_marker_in_a_path_or_comment_excuses_nothing(self) -> None:
        folder = self.write({})
        sub = folder / f"{FAKE}_fixtures"
        sub.mkdir()
        (sub / "conf.py").write_text(
            f"# {FAKE}\nTOKEN = {Q}ghp_{rand(36)}{Q}  # {FAKE}\n", encoding="utf-8"
        )
        self.assertEqual(len(scan_dir(folder)), 1)


class HookWithRealGitleaks(NeedsGitleaks):
    """`gate.py secret-scan` end to end: a staged fake commits, a staged real secret is denied."""

    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        for args in (
            ["init", "-q"],
            ["commit", "-q", "--allow-empty", "-m", "init"],
        ):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                cwd=self.repo,
                check=True,
                capture_output=True,
            )

    def stage_and_hook(self, text: str) -> dict | None:
        (self.repo / "settings_test.py").write_text(text, encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        payload = {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "cwd": str(self.repo),
            "tool_input": {"command": "git commit -m 'add settings test'"},
        }
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("PYTHON_DEV_TOOLKIT_")
        }
        done = subprocess.run(
            [sys.executable, str(GATE), "secret-scan"],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env={**env, "CLAUDE_PROJECT_DIR": str(self.repo)},
            check=True,
            timeout=120,
        )
        return json.loads(done.stdout) if done.stdout.strip() else None

    def test_a_fake_secret_commits(self) -> None:
        self.assertIsNone(self.stage_and_hook(fakes()["anthropic.py"]))

    def test_a_real_looking_secret_is_denied(self) -> None:
        out = self.stage_and_hook(realistic()["anthropic.py"][0])
        assert out is not None
        spec = out["hookSpecificOutput"]
        self.assertEqual(spec["permissionDecision"], "deny")
        self.assertIn(
            "settings_test.py:1 (anthropic-api-key)", spec["permissionDecisionReason"]
        )


if __name__ == "__main__":
    unittest.main()
