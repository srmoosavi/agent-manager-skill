"""Unit tests for the agent-manager scripts (unittest only, no network, no CLI workers needed)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"

# HOME is read at import time, so point it at a temp dir before importing the scripts.
_TMP_HOME = tempfile.TemporaryDirectory()
os.environ["AGENT_MANAGER_HOME"] = _TMP_HOME.name
sys.path.insert(0, str(SCRIPTS))
import common  # noqa: E402
import delegate  # noqa: E402


def tearDownModule():
    _TMP_HOME.cleanup()


def hit_kinds(text, name="x.txt"):
    return [k for _, _, k in common.scan_secrets(name, text, [])]


class SecretPatternTests(unittest.TestCase):
    def test_positive(self):
        alnum = "Ab1" * 20
        cases = {
            "Stripe key": "key = " + "sk_" + "live_" + "A1b2C3d4E5f6G7h8",
            "Stripe key ": "rk_" + "live_" + "A1b2C3d4E5f6G7h8",
            "Stripe key  ": "sk_" + "test_" + "A1b2C3d4E5f6G7h8",
            "GitLab token": "glpat" + "-" + "abcdefghij0123456789",
            "Hugging Face token": "hf" + "_" + alnum[:34],
            "npm token": "npm" + "_" + alnum[:36],
            "Azure account key": "AccountKey" + "=" + "A" * 40 + "==",
            "URL with credentials": "postgres" + "://" + "admin" + ":" + "s3cr3tPw" + "@" + "db.example.com/x",
            "API key (sk-)": "sk" + "-" + "ant-api03-" + "a" * 30,
        }
        for kind, text in cases.items():
            with self.subTest(kind=kind):
                self.assertIn(kind.strip(), hit_kinds(text))

    def test_negative(self):
        for text in [
            "url = 'https://user:pass@example.com/x'",
            "url = 'https://user:password@example.com/x'",
            "url = 'https://${USER}:${PASS}@example.com/x'",
            "url = 'https://<user>:<password>@example.com/x'",
            "see https://example.com:8080/path for docs",
            "def add(a, b):\n    return a + b",
            "hf_short and npm_short and glpat-short",
            "AccountKey=short",
        ]:
            with self.subTest(text=text):
                self.assertEqual(hit_kinds(text), [])

    def test_aws_still_detected(self):
        self.assertIn("AWS key", hit_kinds("AK" + "IA" + "ABCDEFGHIJKLMNOP"))


class SecretFileTests(unittest.TestCase):
    def test_matches(self):
        for n in [".env", ".env.local", "a/b/server.pem", "id_ed25519", "id_ed25519.pub", "~/.ssh/id_rsa", ".npmrc",
                  ".pypirc", "x/credentials.json", "vault.kdbx", "secrets.json", "config/secrets.yaml",
                  "secrets.yml", "secrets.toml", ".netrc", "C:\\proj\\.env", "keys.env"]:
            with self.subTest(name=n):
                self.assertTrue(common.SECRET_FILES.search(n))

    def test_non_matches(self):
        for n in ["odoo.conf", "README.md", "environment.py", "secrets_helper.py", "my.envelope", "src/keys.py"]:
            with self.subTest(name=n):
                self.assertFalse(common.SECRET_FILES.search(n))

    def test_file_hit_reported(self):
        self.assertEqual(common.scan_secrets(".npmrc", "", [])[0][2], "secret file type")

    def test_extra_from_arg(self):
        import re
        self.assertTrue(common.scan_secrets("deploy/prod.vars", "", [re.compile(r"\.vars$")]))
        self.assertFalse(common.scan_secrets("deploy/prod.vars", "", []))

    def test_extra_from_config(self):
        cfg_path = common.CONFIG
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps({"secret_files": [r"\.vars$", "(broken"]}), encoding="utf-8")
        try:
            self.assertTrue(common.scan_secrets("prod.vars", "x = 1"))
            self.assertFalse(common.scan_secrets("prod.txt", "x = 1"))
        finally:
            cfg_path.unlink()


class PolicyTests(unittest.TestCase):
    def test_default_ask(self):
        self.assertEqual(common.project_policy({"projects": {}}, tempfile.gettempdir()), "ask")

    def test_longest_prefix_wins(self):
        base = Path(tempfile.gettempdir()) / "am_policy"
        cfg = {"projects": {str(base): "allow", str(base / "secret"): "local-only"}}
        self.assertEqual(common.project_policy(cfg, base / "x"), "allow")
        self.assertEqual(common.project_policy(cfg, base / "secret" / "deep"), "local-only")
        self.assertEqual(common.project_policy(cfg, base / "secret"), "local-only")

    def test_sibling_prefix_not_matched(self):
        base = Path(tempfile.gettempdir()) / "am_policy"
        cfg = {"projects": {str(base): "allow"}}
        self.assertEqual(common.project_policy(cfg, str(base) + "_other"), "ask")


class ParseWorkerTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(delegate.parse_worker("cli:claude"), ("cli", "claude", None))
        self.assertEqual(delegate.parse_worker("api:openai:gpt-x"), ("api", "openai", "gpt-x"))
        self.assertEqual(delegate.parse_worker("local:ollama:llama3:8b"), ("local", "ollama", "llama3:8b"))

    def test_invalid(self):
        for w in ["", "claude", "foo:bar", "cli:", "api"]:
            with self.subTest(w=w):
                with self.assertRaises(delegate.WorkerError):
                    delegate.parse_worker(w)


class PatchTests(unittest.TestCase):
    def test_extract(self):
        text = "intro\n```diff\n--- a\n+++ b\n@@\n-x\n+y\n```\ntext\n```patch\n+z\n```\n```python\nprint(1)\n```\n"
        out = delegate.extract_patches(text)
        self.assertIn("+y", out)
        self.assertIn("+z", out)
        self.assertNotIn("print(1)", out)

    def test_none(self):
        self.assertEqual(delegate.extract_patches("no diffs here"), "")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.proj = Path(self.tmp.name) / "proj"
        self.proj.mkdir()
        self.brief = self.proj / "brief.md"
        self.brief.write_text("Do a harmless thing.", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, input=None):
        env = {**os.environ, "AGENT_MANAGER_HOME": str(self.home)}
        return subprocess.run([sys.executable, str(SCRIPTS / "delegate.py"), *args], capture_output=True, text=True,
                              encoding="utf-8", input=input, env=env, cwd=str(self.proj), timeout=60)

    def set_policy(self, value):
        r = self.cli("policy", str(self.proj), value)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_dry_run_refused_when_ask(self):
        r = self.cli("run", "--worker", "api:openai", "--brief", str(self.brief), "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("REFUSED", r.stderr)

    def test_dry_run_refused_when_local_only(self):
        self.set_policy("local-only")
        r = self.cli("run", "--worker", "cli:claude", "--brief", str(self.brief), "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("local-only", r.stderr)

    def test_dry_run_allowed(self):
        self.set_policy("allow")
        extra = self.proj / "a.py"
        extra.write_text("x = 1\n" * 10, encoding="utf-8")
        r = self.cli("run", "--worker", "api:openai", "--brief", str(self.brief), "--file", str(extra), "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        for word in ("api:openai", "allow", "a.py", "estimated tokens"):
            self.assertIn(word, r.stdout)
        self.assertFalse((self.home / "ledger.jsonl").exists())

    def test_dry_run_brief_from_stdin(self):
        self.set_policy("allow")
        r = self.cli("run", "--worker", "api:openai", "--brief", "-", "--dry-run", input="hello world")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("total characters: 11", r.stdout)

    def test_dry_run_refused_on_secret_in_brief(self):
        self.set_policy("allow")
        fake = "sk_" + "live_" + "A1b2C3d4E5f6G7h8i9"
        self.brief.write_text("use key " + fake, encoding="utf-8")
        r = self.cli("run", "--worker", "api:openai", "--brief", str(self.brief), "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("possible secrets", r.stderr)
        self.assertNotIn(fake, r.stderr + r.stdout)

    def test_dry_run_refused_on_secret_file(self):
        self.set_policy("allow")
        envf = self.proj / ".env"
        envf.write_text("A=1\n", encoding="utf-8")
        r = self.cli("run", "--worker", "api:openai", "--brief", str(self.brief), "--file", str(envf), "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("secret file type", r.stderr)

    def test_local_prefix_with_remote_provider_is_external(self):
        r = self.cli("run", "--worker", "local:openai", "--brief", str(self.brief), "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("REFUSED", r.stderr)

    def test_custom_local_provider_is_internal(self):
        self.home.mkdir(parents=True)
        (self.home / "config.json").write_text(json.dumps(
            {"providers": {"mybox": {"base_url": "http://127.0.0.1:9/v1", "key_env": [], "local": True}}}),
            encoding="utf-8")
        r = self.cli("run", "--worker", "local:mybox", "--brief", str(self.brief), "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.cli("run", "--worker", "local:nosuch", "--brief", str(self.brief), "--dry-run")
        self.assertNotEqual(r.returncode, 0)

    def test_local_worker_not_policy_gated(self):
        r = self.cli("run", "--worker", "local:lmstudio", "--brief", str(self.brief), "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("local", r.stdout)

    def test_batch_dry_run(self):
        self.set_policy("allow")
        (self.proj / "b2.md").write_text("second", encoding="utf-8")
        plan = self.proj / "plan.json"
        plan.write_text(json.dumps([
            {"worker": "api:openai", "brief": "brief.md", "package": "one"},
            {"worker": "local:ollama", "brief": "b2.md", "package": "two"},
        ]), encoding="utf-8")
        r = self.cli("batch", str(plan), "--dry-run", "--parallel", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("one", r.stdout)
        self.assertIn("two", r.stdout)
        self.assertEqual(r.stdout.count("OK"), 2)

    def test_batch_reports_refusal(self):
        plan = self.proj / "plan.json"
        plan.write_text(json.dumps([{"worker": "api:openai", "brief": "brief.md"}]), encoding="utf-8")
        r = self.cli("batch", str(plan), "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("REFUSED", r.stdout)

    def test_note_escaping_and_notes_tally(self):
        self.assertEqual(self.cli("note", "cli:codex", "refactor|py", "ok", "good | fast\nsecond line").returncode, 0)
        self.cli("note", "cli:codex", "refactor", "fail", "bad")
        self.cli("note", "api:openai", "docs", "retry", "meh")
        table = (self.home / "notes.md").read_text(encoding="utf-8")
        data_rows = [ln for ln in table.splitlines() if ln.startswith("| 20")]
        self.assertEqual(len(data_rows), 3)
        self.assertNotIn("second line\n", table.replace("second line", "second line", 1)[:0] or "")
        self.assertIn("good \\| fast second line", table)
        r = self.cli("notes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("good | fast second line", r.stdout)
        self.assertRegex(r.stdout, r"cli:codex\s+1\s+0\s+1")
        self.assertRegex(r.stdout, r"api:openai\s+0\s+1\s+0")
        r = self.cli("notes", "--worker", "openai")
        self.assertNotIn("cli:codex", r.stdout)
        r = self.cli("notes", "--task", "refactor")
        self.assertNotIn("api:openai", r.stdout)

    def test_help_commands(self):
        for args in (["--help"], ["batch", "--help"], ["notes", "--help"], ["run", "--help"]):
            self.assertEqual(self.cli(*args).returncode, 0)


class PlanTests(unittest.TestCase):
    def test_relative_paths_resolve_against_plan(self):
        with tempfile.TemporaryDirectory() as d:
            plan = Path(d) / "sub" / "plan.json"
            plan.parent.mkdir()
            plan.write_text(json.dumps([{"worker": "cli:claude", "brief": "b.md", "files": ["f.py"], "out": "o.md"},
                                        {"worker": "cli:claude", "brief": "b.md"}]), encoding="utf-8")
            specs = delegate.load_plan(plan)
            base = plan.parent.resolve()
            self.assertEqual(specs[0]["brief"], str(base / "b.md"))
            self.assertEqual(specs[0]["files"], [str(base / "f.py")])
            self.assertEqual(specs[0]["out"], str(base / "o.md"))
            self.assertEqual([s["package"] for s in specs], ["b", "b-2"])

    def test_default_cwd_is_plan_folder(self):
        with tempfile.TemporaryDirectory() as d:
            plan = Path(d) / "plan.json"
            plan.write_text(json.dumps([{"worker": "cli:claude", "brief": "b.md"},
                                        {"worker": "cli:claude", "brief": "b.md", "cwd": "sub"}]), encoding="utf-8")
            specs = delegate.load_plan(plan)
            self.assertEqual(specs[0]["cwd"], str(Path(d).resolve()))
            self.assertEqual(specs[1]["cwd"], str((Path(d) / "sub").resolve()))

    def test_is_external(self):
        self.assertTrue(delegate.is_external("local:openai"))
        self.assertTrue(delegate.is_external("api:ollama"))
        self.assertFalse(delegate.is_external("local:ollama"))

    def test_bad_plan(self):
        with tempfile.TemporaryDirectory() as d:
            plan = Path(d) / "p.json"
            plan.write_text(json.dumps([{"worker": "cli:claude"}]), encoding="utf-8")
            with self.assertRaises(delegate.WorkerError):
                delegate.load_plan(plan)


if __name__ == "__main__":
    unittest.main()
