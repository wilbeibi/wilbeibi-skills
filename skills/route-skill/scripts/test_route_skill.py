#!/usr/bin/env python3
"""Three offline CLI scenarios: discover/fetch, cache/refresh, link ownership."""
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("router", Path(__file__).with_name("route_skill.py"))
router = importlib.util.module_from_spec(spec)
spec.loader.exec_module(router)


class Scenarios(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.project = self.home / "project"
        self.project.mkdir()
        (self.project / ".git").mkdir()
        old_cwd = Path.cwd()
        os.chdir(self.project)
        self.addCleanup(os.chdir, old_cwd)
        self.env = patch.dict(os.environ, {
            "HOME": str(self.home),
            "XDG_CACHE_HOME": str(self.home / "cache"),
            "LOAD_SKILL_REPO": "wilbeibi/wilbeibi-skills",
            "LOAD_SKILL_REF": "main",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.checkout_mock = patch.object(router, "checkout", return_value=None).start()
        self.addCleanup(patch.stopall)
        self.revision = "a" * 40
        self.bodies = {
            "SKILL.md": b"---\nname: chart\ndescription: Draw charts\n---\nRead scripts/draw.py.\n",
            "scripts/draw.py": b"print('chart')\n",
            "assets/theme.txt": b"blue\n",
        }
        self.files = [
            {"path": p, "sha256": hashlib.sha256(b).hexdigest(), "executable": p.endswith(".py")}
            for p, b in self.bodies.items()
        ]
        self.catalog = {
            "schema": 1,
            "skills": [
                {"name": "chart", "description": "Draw charts", "compatibility": "Python", "files": self.files},
                {"name": "other", "description": "Unrelated", "files": []},
            ],
        }
        self.requests = []
        patch.object(router, "download", side_effect=self.download).start()

    def download(self, url):
        self.requests.append(url)
        if "/commits/" in url:
            return json.dumps({"sha": self.revision}).encode()
        if url.endswith("/catalog.json"):
            return json.dumps(self.catalog).encode()
        prefix = f"https://raw.githubusercontent.com/wilbeibi/wilbeibi-skills/{self.revision}/skills/chart/"
        if url.startswith(prefix):
            return self.bodies[url[len(prefix):]]
        raise AssertionError(f"unexpected download: {url}")

    def run_cli(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["route_skill.py", *args]), redirect_stdout(stdout), redirect_stderr(stderr):
            router.main()
        return stdout.getvalue(), stderr.getvalue()

    def get(self, *extra):
        output, _ = self.run_cli("get", "chart", *extra)
        return Path(output.strip())

    def test_discovery_and_first_use_fetch_only_selected_skill(self):
        output, _ = self.run_cli("list", "chart")
        self.assertIn("requires: Python", output)
        self.assertEqual(len(self.requests), 2)
        self.assertFalse(any("/skills/" in url for url in self.requests))
        self.requests.clear()
        self.run_cli("list")
        self.assertEqual(self.requests, [])

        md = self.get()
        self.assertEqual(md.read_bytes(), self.bodies["SKILL.md"])
        self.assertEqual((md.parent / "assets/theme.txt").read_bytes(), b"blue\n")
        self.assertTrue((md.parent / "scripts/draw.py").stat().st_mode & 0o111)
        self.assertEqual(len(self.requests), 3)
        self.assertFalse((self.home / ".agents").exists())
        self.assertFalse((self.project / ".agents").exists())

    def test_cache_reused_offline_and_failed_refresh_preserves_it(self):
        old = self.get()
        for path in (self.home / "cache").rglob("*"):
            os.utime(path, (1, 1))
        with patch.object(router, "download", side_effect=AssertionError("network forbidden")):
            self.assertEqual(self.get(), old)

        self.revision = "b" * 40
        self.bodies["assets/theme.txt"] = b"corrupt\n"
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.get("--refresh")
        self.assertEqual(self.get(), old)
        self.assertEqual((old.parent / "assets/theme.txt").read_bytes(), b"blue\n")

        self.bodies["assets/theme.txt"] = b"red\n"
        self.files[2]["sha256"] = hashlib.sha256(b"red\n").hexdigest()
        new = self.get("--refresh")
        self.assertNotEqual(old, new)
        self.assertEqual((old.parent / "assets/theme.txt").read_bytes(), b"blue\n")
        self.assertEqual((new.parent / "assets/theme.txt").read_bytes(), b"red\n")

    def test_links_respect_ownership_scope_and_conflicts(self):
        root = self.home / "checkout"
        skill = root / "skills/chart"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(self.bodies["SKILL.md"])
        self.checkout_mock.return_value = root
        for d in (".claude/skills", ".hermes/skills", ".gemini/config/skills"):
            (self.home / d).mkdir(parents=True)

        conflict = self.home / ".hermes/skills/chart"
        conflict.mkdir()
        with self.assertRaisesRegex(ValueError, "unmanaged target"):
            self.run_cli("link", "chart")
        self.assertFalse((self.home / ".agents/skills/chart").exists())
        conflict.rmdir()

        canon = self.home / ".agents/skills"
        (canon / "unrelated").mkdir(parents=True)
        lock = canon.parent / ".skill-lock.json"
        lock.write_text('{"skills":{"chart":{"source":"wilbeibi/wilbeibi-skills"}}}')
        before = lock.read_bytes()
        broken = self.home / ".claude/skills/broken"
        broken.symlink_to("/nonexistent/unrelated")

        self.run_cli("link", "chart")
        self.assertEqual((canon / "chart").resolve(), root / "skills/chart")
        mirror = self.home / ".hermes/skills/chart"
        mirror.unlink()
        self.run_cli("sync")
        self.assertTrue(mirror.is_symlink())
        self.run_cli("unlink", "chart")
        self.assertFalse((canon / "chart").is_symlink())
        self.assertFalse(mirror.is_symlink())
        self.assertTrue(broken.is_symlink())
        self.assertFalse((self.home / ".claude/skills/unrelated").exists())
        self.assertEqual(lock.read_bytes(), before)

        self.run_cli("link", "chart", "-p")
        self.assertEqual((self.project / ".agents/skills/chart").resolve(), root / "skills/chart")
        self.assertFalse((self.home / ".agents/skills/chart").exists())

    def test_agents_frontmatter_restricts_links_to_named_agents(self):
        root = self.home / "checkout"
        skill = root / "skills/chart"
        skill.mkdir(parents=True)
        skill_md = skill / "SKILL.md"
        skill_md.write_bytes(self.bodies["SKILL.md"])
        self.checkout_mock.return_value = root
        native = (".codex/skills", ".pi/agent/skills")
        for d in (".claude/skills", ".hermes/skills", ".gemini/config/skills", *native):
            (self.home / d).mkdir(parents=True)

        # Unrestricted: the shared dir and every mirror, but not agents that read
        # the shared dir natively; a mirror there lists every skill twice.
        self.run_cli("link", "chart")
        self.assertTrue((self.home / ".agents/skills/chart").is_symlink())
        self.assertTrue((self.home / ".claude/skills/chart").is_symlink())
        for d in native:
            self.assertFalse((self.home / d / "chart").is_symlink(), f"duplicate mirror in {d}")

        # Restricting an already-linked skill prunes the mirrors it may no longer have,
        # but keeps the canonical link so sync still knows this checkout owns it.
        skill_md.write_bytes(b"---\nname: chart\nagents: [hermes]\ndescription: Draw charts\n---\nBody.\n")
        self.run_cli("link", "chart")
        self.assertTrue((self.home / ".hermes/skills/chart").is_symlink())
        self.assertTrue((self.home / ".agents/skills/chart").is_symlink())
        self.assertFalse((self.home / ".claude/skills/chart").exists())
        self.assertFalse((self.home / ".gemini/config/skills/chart").exists())

        # sync repairs the hermes mirror without reviving the claude one.
        (self.home / ".hermes/skills/chart").unlink()
        self.run_cli("sync")
        self.assertTrue((self.home / ".hermes/skills/chart").is_symlink())
        self.assertFalse((self.home / ".claude/skills/chart").exists())

        self.run_cli("unlink", "chart")
        self.assertFalse((self.home / ".hermes/skills/chart").is_symlink())

        skill_md.write_bytes(b"---\nname: chart\nagents: [nope]\ndescription: Draw charts\n---\nBody.\n")
        with self.assertRaisesRegex(ValueError, "unknown agents"):
            self.run_cli("link", "chart")

    def test_antigravity_global_links_follow_checkout_selection(self):
        root = self.home / "checkout"
        skill = root / "skills/chart"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(self.bodies["SKILL.md"])
        self.checkout_mock.return_value = root

        antigravity = self.home / ".gemini/config/skills"
        link = antigravity / "chart"
        self.run_cli("link", "chart")
        self.assertFalse(antigravity.parent.exists())

        (self.home / ".gemini/antigravity-cli").mkdir(parents=True)
        self.run_cli("sync")
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), skill)
        self.run_cli("unlink", "chart")
        self.assertFalse(link.is_symlink())

    def test_links_work_when_canonical_dir_is_itself_a_symlink(self):
        """Hosts that keep the skills root elsewhere symlink ~/.agents/skills to it.
        Relative targets resolve against the physical dir, so the link must be
        computed from there or every canonical link dangles."""
        root = self.home / "checkout"
        skill = root / "skills/chart"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(self.bodies["SKILL.md"])
        self.checkout_mock.return_value = root

        # Canonical root lives two levels deeper, reached through a symlink.
        physical = self.home / "config/agents/skills"
        physical.mkdir(parents=True)
        (self.home / ".agents").mkdir()
        (self.home / ".agents/skills").symlink_to(physical)
        (self.home / ".claude/skills").mkdir(parents=True)

        self.run_cli("link", "chart")

        canonical = self.home / ".agents/skills/chart"
        self.assertTrue(canonical.is_symlink())
        self.assertTrue(canonical.exists(), "canonical link dangles through the symlinked root")
        self.assertEqual(canonical.resolve(), skill.resolve())
        # Reaching it by its physical path must work too.
        self.assertTrue((physical / "chart").exists())
        # sync recognises the link as checkout-owned rather than unmanaged.
        self.run_cli("sync")
        self.assertTrue(canonical.exists())

    def test_words_match_across_file_names_and_a_named_miss_refuses_substitution(self):
        """The two ways routing used to go wrong: silent miss, and silent substitution.

        A lens name lives in a file name, not the description, so a whole-query
        substring match reported "no matching skill" for something present."""
        self.catalog["skills"][1]["files"] = [
            {"path": "RUSS-COX.md", "sha256": "0" * 64, "executable": False},
        ]

        output, _ = self.run_cli("list", "russ cox unrelated")
        self.assertIn("other:", output)
        self.assertNotIn("chart:", output)

        # A hyphenated name is a claim that the skill exists; a neighbour is not it.
        with self.assertRaises(ValueError) as caught:
            self.run_cli("list", "chart-ingest")
        self.assertIn("no skill named 'chart-ingest'", str(caught.exception))
        self.assertIn("nearest by keyword: chart", str(caught.exception))
        self.assertIn("do not load a neighbour", str(caught.exception))

        # A bare word stays a topic search, neighbours and all.
        output, _ = self.run_cli("list", "draw")
        self.assertIn("chart:", output)


if __name__ == "__main__":
    unittest.main()
