#!/usr/bin/env python3

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("slop.py")


def load_slop():
    spec = importlib.util.spec_from_file_location("slop_mod", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def init_repo(root: Path) -> None:
    for cmd in (
        ["git", "init", "-q", "-b", "main", "."],
        ["git", "config", "user.email", "t@t"],
        ["git", "config", "user.name", "t"],
        ["git", "config", "commit.gpgsign", "false"],
    ):
        subprocess.run(cmd, cwd=root, check=True)


def commit_all(root: Path, msg: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", msg], cwd=root, check=True)


def run_slop(cwd: Path, *args: str, env_extra: dict[str, str] | None = None):
    env = dict(os.environ, **(env_extra or {}))
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=env,
    )


class SlopUnitTests(unittest.TestCase):
    def setUp(self):
        self.slop = load_slop()

    def test_file_bucket_classifies_prod_tests_and_docs_locks(self):
        for p in ("src/app.rs", "scripts/deploy.sh", "migrations/001.sql", "Makefile"):
            self.assertEqual(self.slop.file_bucket(p), "prod", p)
        for p in ("tests/a.py", "src/foo_test.go", "src/foo_tests.rs", "web/a.test.ts", "FooTests.java", "fixtures/x.py"):
            self.assertEqual(self.slop.file_bucket(p), "tests", p)
        for p in ("README.md", "docs/guide.rst", "Cargo.lock", "package-lock.json", "uv.lock", "go.sum"):
            self.assertEqual(self.slop.file_bucket(p), "docs", p)

    def test_parse_args_budget_forms(self):
        self.assertEqual(self.slop.parse_args(["main", "--budget", "50"]), ("main", None, False, 50))
        self.assertEqual(self.slop.parse_args(["--budget=0"]), ("HEAD", None, False, 0))
        self.assertEqual(self.slop.parse_args(["HEAD~1", "--budget", "-15", "--all"]), ("HEAD~1", None, True, -15))
        self.assertEqual(self.slop.parse_args(["main", "--scope", "pkg"]), ("main", "pkg", False, None))
        self.assertEqual(self.slop.parse_args(["--scope=."]), ("HEAD", ".", False, None))
        for bad in (["--budget"], ["--budget", "abc"], ["--budget=nope"], ["--scope"], ["--scope="], ["--bogus"]):
            with self.assertRaises(SystemExit) as ctx:
                self.slop.parse_args(bad)
            self.assertEqual(ctx.exception.code, 1)

    def test_auto_scope_selects_and_collapses_existing_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "api" / "src" / "volumes").mkdir(parents=True)
            (root / "runner" / "internal" / "casgc").mkdir(parents=True)
            (root / "runner" / "internal" / "build").mkdir(parents=True)
            old = os.getcwd()
            os.chdir(root)
            try:
                self.assertEqual(self.slop.auto_scope(["mod.py"]), ["."])
                self.assertEqual(self.slop.auto_scope(["mod.py", "api/src/a.rs"]), ["."])
                self.assertEqual(
                    self.slop.auto_scope(["api/src/volumes/a.rs", "api/src/volumes/b.rs"]),
                    ["api/src/volumes"],
                )
                self.assertEqual(
                    self.slop.auto_scope(["api/src/main.rs", "api/src/volumes/a.rs"]),
                    ["api/src"],
                )
                self.assertEqual(
                    self.slop.auto_scope(["runner/internal/casgc/a.go", "runner/internal/build/b.go"]),
                    ["runner/internal/build", "runner/internal/casgc"],
                )
                self.assertEqual(
                    self.slop.auto_scope(["api/src/deleted_mod/gone.rs"]),
                    ["api/src"],
                )
            finally:
                os.chdir(old)


class SlopBudgetIntegrationTests(unittest.TestCase):
    def test_budget_counts_prod_only_and_exits_3_when_exceeded(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            init_repo(repo)
            (repo / "app.sh").write_text("#!/bin/sh\necho hi\n")
            commit_all(repo, "base")

            # +30 prod lines, +100 test lines, +100 doc lines, +100 lock lines
            (repo / "app.sh").write_text("#!/bin/sh\necho hi\n" + "echo x\n" * 30)
            (repo / "tests").mkdir()
            (repo / "tests" / "app_test.sh").write_text("echo t\n" * 100)
            (repo / "README.md").write_text("doc\n" * 100)
            (repo / "Cargo.lock").write_text("lock\n" * 100)

            # Exact boundary passes
            ok = run_slop(repo, "HEAD", "--budget", "30")
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("budget ok: prod net +30 <= 30", ok.stdout)

            # Over by 1 exits 3 and names only the prod grower
            over = run_slop(repo, "HEAD", "--budget", "29")
            self.assertEqual(over.returncode, 3, over.stdout + over.stderr)
            self.assertIn("budget exceeded: prod net +30 > 29 (over by +1", over.stdout)
            self.assertIn("app.sh", over.stdout)
            self.assertNotIn("app_test.sh", over.stdout.split("largest prod additions:")[1])
            self.assertNotIn("README.md", over.stdout.split("largest prod additions:")[1])

            # Without --budget, exits 0
            plain = run_slop(repo, "HEAD")
            self.assertEqual(plain.returncode, 0, plain.stdout + plain.stderr)

    def test_untracked_prod_file_counts_and_deletions_earn_back_budget(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            init_repo(repo)
            (repo / "legacy.sh").write_text("echo old\n" * 50)
            commit_all(repo, "base")

            # Add untracked 40-line prod file without deleting legacy -> +40 > 0 -> exit 3
            (repo / "fresh.sh").write_text("echo new\n" * 40)
            over = run_slop(repo, "HEAD", "--budget", "0")
            self.assertEqual(over.returncode, 3, over.stdout + over.stderr)
            self.assertIn("prod net +40 > 0", over.stdout)
            self.assertIn("fresh.sh", over.stdout)

            # Delete legacy.sh (-50) -> net -10 <= 0 -> exit 0; strict --budget -11 -> exit 3
            (repo / "legacy.sh").unlink()
            ok = run_slop(repo, "HEAD", "--budget", "0")
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("budget ok: prod net -10 <= 0", ok.stdout)

            strict = run_slop(repo, "HEAD", "--budget", "-11")
            self.assertEqual(strict.returncode, 3, strict.stdout + strict.stderr)

    def test_commits_the_base_gained_after_the_fork_are_not_the_change(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            init_repo(repo)
            (repo / "app.sh").write_text("echo hi\n")
            commit_all(repo, "base")
            subprocess.run(["git", "checkout", "-q", "-b", "feature"], cwd=repo, check=True)
            (repo / "mine.sh").write_text("echo mine\n" * 5)
            commit_all(repo, "mine")
            subprocess.run(["git", "checkout", "-q", "main"], cwd=repo, check=True)
            (repo / "theirs.sh").write_text("echo theirs\n" * 40)
            commit_all(repo, "theirs")
            subprocess.run(["git", "checkout", "-q", "feature"], cwd=repo, check=True)

            # A plain diff against main's tip reads their +40 as this branch's -40.
            res = run_slop(repo, "main", "--budget", "5")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("budget ok: prod net +5 <= 5", res.stdout)
            self.assertNotIn("theirs.sh", res.stdout)
            over = run_slop(repo, "main", "--budget", "4")
            self.assertEqual(over.returncode, 3, over.stdout + over.stderr)

    def test_clean_tree_respects_budget(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            init_repo(repo)
            (repo / "a.sh").write_text("echo 1\n")
            commit_all(repo, "base")

            self.assertEqual(run_slop(repo, "HEAD", "--budget", "0").returncode, 0)
            self.assertEqual(run_slop(repo, "HEAD", "--budget", "-1").returncode, 3)


class SlopCloneGrowthTests(unittest.TestCase):
    def _make_fake_uvx(self, bindir: Path, clone_seq: list[int]) -> None:
        state = bindir / "call_idx"
        state.write_text("0")
        seq_json = json.dumps(clone_seq)
        uvx = bindir / "uvx"
        uvx.write_text(
            f"""#!/usr/bin/env python3
import json, pathlib, sys
args = sys.argv[1:]
if "--output-format" in args:
    sf = pathlib.Path({state.as_posix()!r})
    idx = int(sf.read_text())
    sf.write_text(str(idx + 1))
    seq = {seq_json}
    cl = seq[idx] if idx < len(seq) else 0
    print(json.dumps({{
        "files_scanned": 1, "total_loc": 50, "high_cc_functions": 0,
        "clone_loc": cl, "verbosity_flagged_loc": cl, "erosion": 0.0, "verbosity": cl / 50.0,
    }}))
else:
    print("")
"""
        )
        uvx.chmod(uvx.stat().st_mode | stat.S_IXUSR)

    def test_prod_clone_growth_reported_only_when_prod_clones_increase(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "repo"
            bindir = root / "bin"
            repo.mkdir()
            bindir.mkdir()
            init_repo(repo)
            (repo / "mod.py").write_text("def f():\n    return 1\n")
            commit_all(repo, "base")
            (repo / "mod.py").write_text("def f():\n    return 1\n\ndef g():\n    return 1\n")

            env = {"PATH": f"{bindir}:{os.environ['PATH']}"}

            # Prod clone grows 0 -> 16: must report
            self._make_fake_uvx(bindir, [0, 16])
            grew = run_slop(repo, "HEAD", "--budget", "10", env_extra=env)
            self.assertEqual(grew.returncode, 0, grew.stdout + grew.stderr)
            self.assertIn("clone growth (prod): +16 lines (0 -> 16)", grew.stdout)

            # Prod clone unchanged 16 -> 16: must stay silent
            self._make_fake_uvx(bindir, [16, 16])
            flat = run_slop(repo, "HEAD", "--budget", "10", env_extra=env)
            self.assertEqual(flat.returncode, 0, flat.stdout + flat.stderr)
            self.assertNotIn("clone growth (prod)", flat.stdout)

            # Only test file changed with clone growth 0 -> 20: must stay silent for prod
            subprocess.run(["git", "checkout", "--", "mod.py"], cwd=repo, check=True)
            (repo / "tests").mkdir()
            (repo / "tests" / "test_mod.py").write_text("def test_a():\n    assert 1\n")
            self._make_fake_uvx(bindir, [0, 20])
            test_only = run_slop(repo, "HEAD", "--budget", "0", env_extra=env)
            self.assertEqual(test_only.returncode, 0, test_only.stdout + test_only.stderr)
            self.assertNotIn("clone growth (prod)", test_only.stdout)

    def test_auto_scope_limits_scan_to_touched_dirs_unless_overridden(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "repo"
            bindir = root / "bin"
            log = root / "uvx.log"
            repo.mkdir()
            bindir.mkdir()
            init_repo(repo)
            (repo / "pkg" / "sub").mkdir(parents=True)
            (repo / "other").mkdir()
            (repo / "pkg" / "sub" / "a.py").write_text("def f():\n    return 1\n")
            (repo / "other" / "b.py").write_text("def g():\n    return 2\n")
            commit_all(repo, "base")
            (repo / "pkg" / "sub" / "a.py").write_text("def f():\n    return 3\n")
            (repo / "README.md").write_text("root doc does not widen scb scope\n")

            uvx = bindir / "uvx"
            uvx.write_text(
                f"""#!/usr/bin/env python3
import json, pathlib, sys
args = sys.argv[1:]
with pathlib.Path({log.as_posix()!r}).open("a") as fh:
    fh.write(json.dumps(args) + "\\n")
if "--output-format" in args:
    print(json.dumps({{
        "files_scanned": 1, "total_loc": 10, "high_cc_functions": 0,
        "clone_loc": 0, "verbosity_flagged_loc": 0, "erosion": 0.0, "verbosity": 0.0,
    }}))
"""
            )
            uvx.chmod(uvx.stat().st_mode | stat.S_IXUSR)
            env = {"PATH": f"{bindir}:{os.environ['PATH']}"}

            auto = run_slop(repo, "HEAD", env_extra=env)
            self.assertEqual(auto.returncode, 0, auto.stdout + auto.stderr)
            self.assertIn("findings on touched lines (pkg/sub):", auto.stdout)
            calls = [json.loads(ln) for ln in log.read_text().splitlines()]
            scan_targets = [c[2] for c in calls if c[:2] == ["scb-check", "check"] and "--output-format" not in c]
            self.assertEqual(scan_targets, ["pkg/sub"])

            log.write_text("")
            explicit = run_slop(repo, "HEAD", "--scope", ".", env_extra=env)
            self.assertEqual(explicit.returncode, 0, explicit.stdout + explicit.stderr)
            self.assertIn("findings on touched lines (.):", explicit.stdout)
            calls = [json.loads(ln) for ln in log.read_text().splitlines()]
            scan_targets = [c[2] for c in calls if c[:2] == ["scb-check", "check"] and "--output-format" not in c]
            self.assertEqual(scan_targets, ["."])


if __name__ == "__main__":
    unittest.main()
