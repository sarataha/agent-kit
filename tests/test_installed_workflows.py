"""Exercise the workflow safeguards through a temporary installation."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class InstalledWorkflowsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.install = Path(tmp.name) / "kit"
        subprocess.run(
            [ROOT / "install.sh", "--wire-hooks", ROOT / "config.example.json"],
            env={**os.environ, "CLAUDE_DIR": str(cls.install)},
            capture_output=True,
            check=True,
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.env = {
            **os.environ,
            "HOME": str(self.work),
            "PATH": str(self.work) + os.pathsep + os.environ["PATH"],
            "CLAUDE_CODE_SESSION_ID": "build-1",
        }

    def invoke(self, *args, payload=None):
        return subprocess.run(
            args,
            check=False,
            env=self.env,
            cwd=self.work,
            text=True,
            capture_output=True,
            input=json.dumps(payload) if payload is not None else None,
        )

    def fake_gh(self, body):
        gh = self.work / "gh"
        gh.write_text("#!/bin/sh\n" + body)
        gh.chmod(0o755)

    def test_stop_uses_registered_session_and_worktree(self):
        repo = self.work / "repo"
        self.invoke("git", "init", repo).check_returncode()
        (repo / ".claude").mkdir()
        (repo / ".claude/ship-acceptance.json").write_text('{"cmd":"false"}')
        stop = self.install / "hooks/acceptance-stop.sh"
        register = self.install / "skills/_forge/acceptance-session.sh"
        payload = {"session_id": "build-1", "cwd": str(repo)}
        self.assertEqual(self.invoke(stop, payload=payload).returncode, 0)
        self.invoke(register, "start", repo, "true").check_returncode()
        self.assertEqual(self.invoke(stop, payload=payload).returncode, 0)
        (repo / ".claude/ship-acceptance.json").write_text('{"cmd":"true"}')
        self.invoke(register, "start", repo, "exit 7").check_returncode()
        self.assertEqual(
            self.invoke(stop, payload={**payload, "session_id": "other"}).returncode, 0
        )
        self.assertEqual(
            self.invoke(stop, payload={**payload, "cwd": str(self.work)}).returncode, 2
        )
        self.assertEqual(
            self.invoke(stop, payload={**payload, "stop_hook_active": True}).returncode,
            0,
        )
        self.invoke(register, "clear", repo).check_returncode()
        self.assertEqual(self.invoke(stop, payload=payload).returncode, 0)

    def test_ruleset_creation_error_reaches_caller(self):
        self.fake_gh('case "$*" in *POST*) exit 23;; esac\n')
        result = self.invoke(
            self.install / "skills/run-project/protect_dev.sh", "example/demo"
        )
        self.assertEqual(result.returncode, 23)
        self.assertNotIn("created", result.stdout)

    def test_existing_opencode_file_is_preserved(self):
        cfg = self.work / "opencode.json"
        cfg.write_text('{"theme":"example"}')
        result = self.invoke(
            self.install / "skills/run-project/oc_implement.sh",
            "demo",
            self.work,
            "spec.md",
            "log",
            "test.py",
            "--",
            "app.py",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Existing project config", result.stderr)
        self.assertEqual(cfg.read_text(), '{"theme":"example"}')

    def test_acceptance_items_belong_to_acceptance_section(self):
        specs = self.work / "specs"
        shutil.copytree(ROOT / "tests/fixtures/ledger-specs", specs)
        validator = self.install / "skills/plan-project/check_plan.py"
        self.invoke(sys.executable, validator, specs).check_returncode()
        f = specs / "02-budgets.md"
        before, rest = f.read_text().split("## Acceptance", 1)
        _, after = rest.split("## Exercise", 1)
        f.write_text(before + "## Acceptance\n\n## Exercise\n- [ ] Run it\n" + after)
        result = self.invoke(sys.executable, validator, specs)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Acceptance has no", result.stdout)

    def test_land_resolves_sensitive_paths_and_latest_named_checks(self):
        self.env["AGENTS_FIXTURE"] = str(ROOT / "AGENTS.md")
        self.fake_gh("""
case "$*" in
  *check-runs*) printf '%s\n' '{"name":"unit tests","id":2,"source":"check","result":"failure"}' '{"name":"unit tests","id":1,"source":"check","result":"success"}' ;;
  */statuses*) echo '{"name":"lint","id":4,"source":"status","result":"success"}' ;;
  *contents/AGENTS.md*) sed 's/^Required checks:.*/Required checks: lint, unit tests/' "$AGENTS_FIXTURE" | base64 ;;
  */files*) echo '[{"filename":"hooks/demo.sh","additions":1,"deletions":0}]' ;;
  *github.diff*) echo '+demo' ;;
  */pulls/1*) echo '{"user":{"login":"example"},"head":{"sha":"abc","repo":{"full_name":"example/demo"}},"base":{"ref":"main"},"additions":1,"deletions":0}' ;;
  *) exit 1 ;;
esac
""")
        checks = self.install / "skills/land/checks.sh"
        result = self.invoke(checks, "1", "example/demo")
        result.check_returncode()
        self.assertIn("HARDBLOCK sensitive-path", result.stdout)
        self.assertIn("not successful on abc: unit tests", result.stdout)
        gh = self.work / "gh"
        gh.write_text(
            gh.read_text().replace('"result":"failure"', '"result":"success"')
        )
        result = self.invoke(checks, "1", "example/demo")
        result.check_returncode()
        self.assertNotIn("HARDBLOCK required-checks", result.stdout)
