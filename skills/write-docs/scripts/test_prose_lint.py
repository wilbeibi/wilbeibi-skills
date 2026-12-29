#!/usr/bin/env python3

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("prose_lint.py")


def run_lint(
    text: str,
    mode: str = "strict",
    *,
    artifact: str = "generic",
    json_output: bool = True,
):
    command = [sys.executable, str(SCRIPT), "--mode", mode, "--artifact", artifact]
    if json_output:
        command.append("--json")
    command.append("-")
    return subprocess.run(command, input=text, text=True, capture_output=True)


class ProseLintBehaviorTests(unittest.TestCase):
    def test_clean_strict_procedure_has_no_findings(self):
        result = run_lint("Open the valve.\n\nClose the access panel.")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["files"][0]["findings"], [])

    def test_strict_mode_reports_mechanical_rules_with_locations(self):
        text = (
            "Before you continue, verify that the local service has stopped and that no "
            "other process can write to the database during this operation.\n"
            "Don't restart it; inspect the log first.\n"
        )

        result = run_lint(text)
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 1)
        self.assertEqual(
            {(item["line"], item["rule"], item["severity"]) for item in findings},
            {
                (1, "sentence-length", "error"),
                (1, "perfect-tense", "review"),
                (2, "contraction", "error"),
                (2, "semicolon", "error"),
            },
        )

    def test_strict_mode_reviews_perfect_tense_but_natural_mode_allows_it(self):
        text = "The installer has finished. Restart the service.\n"

        strict = json.loads(run_lint(text).stdout)["files"][0]["findings"]
        natural = json.loads(run_lint(text, mode="natural").stdout)["files"][0]["findings"]

        self.assertEqual(
            [(item["rule"], item["severity"]) for item in strict],
            [("perfect-tense", "review")],
        )
        self.assertEqual(natural, [])

    def test_long_paragraph_is_a_review_finding_in_both_modes(self):
        text = " ".join(["Open the panel."] * 7) + "\n"

        for mode in ("strict", "natural"):
            result = run_lint(text, mode=mode)
            findings = json.loads(result.stdout)["files"][0]["findings"]

            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                [(item["rule"], item["severity"]) for item in findings],
                [("paragraph-length", "review")],
            )

    def test_natural_mode_allows_contractions_but_reviews_passive_voice(self):
        result = run_lint(
            "It's ready; the old cache was removed because its actor is irrelevant.",
            mode="natural",
        )
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0)
        self.assertEqual([item["rule"] for item in findings], ["possible-passive"])
        self.assertEqual(findings[0]["severity"], "review")

    def test_natural_sentence_length_is_a_review_prompt(self):
        text = (
            "This paragraph explains the design choice with enough surrounding context to "
            "help a future maintainer understand the tradeoff without opening the original issue or reading the implementation history."
        )

        result = run_lint(text, mode="natural")
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0)
        self.assertEqual(findings[0]["rule"], "sentence-length")
        self.assertEqual(findings[0]["severity"], "review")

    def test_markdown_metadata_code_and_urls_are_ignored(self):
        text = """---
title: Don't perform an analysis; use the tool
---

Run `don't; perform an analysis` and open https://example.com/seamless.

```text
Don't perform an analysis; this seamless line is intentionally long enough to fail every strict check in the checker.
```
"""

        result = run_lint(text)

        self.assertEqual(result.returncode, 0, result.stdout)

    def test_high_confidence_phrases_are_review_findings(self):
        text = (
            "It is important to note that this seamless tool may potentially be able to "
            "perform an analysis of the report."
        )

        result = run_lint(text, mode="natural")
        rules = {item["rule"] for item in json.loads(result.stdout)["files"][0]["findings"]}

        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            rules,
            {"empty-intro", "marketing-claim", "nominalized-action", "stacked-hedge"},
        )

    def test_readme_marketing_claims_are_review_findings(self):
        result = run_lint(
            "This robust and powerful tool gives instant results with no re-explaining.",
            mode="natural",
        )
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0)
        self.assertEqual({item["rule"] for item in findings}, {"marketing-claim"})

    def test_announcements_and_intensifiers_are_review_findings(self):
        text = (
            "This document describes the cache. Simply restart it.\n"
            "This paragraph explains the design; the flag label is clear.\n"
        )

        result = run_lint(text, mode="natural")
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            [(item["line"], item["rule"], item["severity"]) for item in findings],
            [(1, "announcement", "review"), (1, "intensifier", "review")],
        )

    def test_abstract_subject_flags_hidden_actions_but_not_thing_nouns(self):
        text = (
            "The configuration of the server requires a restart.\n"
            "The version of Python must be 3.12.\n"
            "Running the tests takes a minute.\n"
            "According to the schema, the field is optional.\n"
            "In addition to the flags, the config file sets defaults.\n"
        )

        result = run_lint(text, mode="natural")
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            [(item["line"], item["rule"]) for item in findings],
            [(1, "abstract-subject")],
        )

    def test_hedges_are_review_in_strict_and_stacked_only_in_natural(self):
        text = (
            "You may need to restart the service.\n"
            "The cache usually clears itself.\n"
        )

        strict = json.loads(run_lint(text).stdout)["files"][0]["findings"]
        natural = json.loads(run_lint(text, mode="natural").stdout)["files"][0]["findings"]

        self.assertEqual([(item["line"], item["rule"]) for item in strict], [(1, "hedge"), (2, "hedge")])
        self.assertEqual(natural, [])

        stacked = json.loads(
            run_lint("This may possibly help in some cases.", mode="natural").stdout
        )["files"][0]["findings"]
        self.assertEqual([item["rule"] for item in stacked], ["stacked-hedge"])

    def test_long_opening_wordy_phrase_and_redundant_modifier(self):
        text = (
            "If the service is still running after the timeout and the log shows no errors, restart it.\n"
            "In order to deploy, update the future plans first.\n"
        )

        result = run_lint(text, mode="natural")
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            [(item["line"], item["rule"]) for item in findings],
            [(1, "long-opening"), (2, "redundant-modifier"), (2, "wordy-phrase")],
        )

    def test_initialism_does_not_hide_a_long_strict_sentence(self):
        text = (
            "Use the U.S. region when the account needs residency controls and the "
            "administrator must retain every audit record for seven years."
        )

        result = run_lint(text)
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 1)
        self.assertEqual([item["rule"] for item in findings], ["sentence-length"])

    def test_table_cells_are_checked_but_delimiter_rows_are_not(self):
        text = """| Claim | Value |
|---|---|
| Quality | This seamless product changes everything. |
"""

        result = run_lint(text, mode="natural")
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0)
        self.assertEqual([item["rule"] for item in findings], ["marketing-claim"])
        self.assertEqual(findings[0]["line"], 3)

    def test_one_line_ignore_marker_skips_teaching_examples(self):
        text = 'Do not write “perform an analysis.” <!-- prose-lint-ignore -->\n'

        result = run_lint(text, mode="natural")

        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["files"][0]["findings"], [])

    def test_text_output_supports_multiple_files_and_preserves_line_numbers(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.md"
            second = Path(directory) / "second.md"
            first.write_text("Safe sentence.\nDon't continue.\n", encoding="utf-8")
            second.write_text("Stop the service.\n", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--mode",
                    "strict",
                    str(first),
                    str(second),
                ],
                text=True,
                capture_output=True,
            )

        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{first}:2: error contraction", result.stdout)
        self.assertIn(f"{second}: no findings", result.stdout)

    def test_unreadable_input_returns_usage_error(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--mode", "strict", "/missing/prose.md"],
            text=True,
            capture_output=True,
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)

    def test_pr_artifact_blocks_hard_defects_and_reviews_soft_ones(self):
        text = (
            "Saved notes at `/tmp/deep-review/foo-abc123.md` and /Users/alice/work.md.\n\n"
            "This paragraph is hard wrapped at roughly seventy characters so it\n"
            "breaks across three lines on wide monitors instead of letting GitHub\n"
            "reflow it cleanly.\n\n"
            "In v1 we checked #1234, #5678.\n\n"
            "Re-reviewed at abc1234.\n"
            "Re-reviewed at def5678.\n"
        )

        result = run_lint(text, mode="natural", artifact="pr")
        findings = json.loads(result.stdout)["files"][0]["findings"]
        by_rule = {(item["rule"], item["severity"]) for item in findings}

        self.assertEqual(result.returncode, 1)
        self.assertIn(("local-path", "error"), by_rule)
        self.assertIn(("hard-wrap", "error"), by_rule)
        self.assertIn(("duplicate-head-pin", "error"), by_rule)
        self.assertIn(("bare-ref", "review"), by_rule)
        self.assertIn(("iteration-history", "review"), by_rule)

    def test_clean_pr_body_passes_pr_artifact_without_errors(self):
        text = (
            "Closes #2829. Refs #3016 (idle-time eviction for keyed builds).\n\n"
            "**Context.** Named builds hold most bytes on the region NFS. Build retention (#1529) never removes them.\n\n"
            "**Problem.** Eviction skipped the build's own region.\n\n"
            "**Outcome.** Keyed builds evict in every region after 6 hours idle.\n\n"
            "Re-reviewed at f88f88fa7f.\n"
        )

        result = run_lint(text, mode="natural", artifact="pr")
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0, findings)
        self.assertEqual([item for item in findings if item["severity"] == "error"], [])

    def test_reply_artifact_flags_audit_tone_and_local_paths(self):
        text = (
            "Ask: can you change this? That's on me, looks like it would need to wait.\n"
            "See /Users/alice/notes.md and #1001/#1002.\n"
        )

        result = run_lint(text, mode="natural", artifact="reply")
        findings = json.loads(result.stdout)["files"][0]["findings"]
        by_rule = {(item["rule"], item["severity"]) for item in findings}

        self.assertEqual(result.returncode, 1)
        self.assertIn(("local-path", "error"), by_rule)
        self.assertIn(("audit-tone", "review"), by_rule)
        self.assertIn(("bare-ref", "review"), by_rule)

    def test_clean_reply_passes_reply_artifact(self):
        text = (
            "Good catch — fixed in `a1b2c3d`. Dropped the 18-line retry guard so the caller retries directly.\n\n"
            "How about we track the separate cache cleanup in #2832 (eviction unlink race)?\n"
        )

        result = run_lint(text, mode="natural", artifact="reply")
        findings = json.loads(result.stdout)["files"][0]["findings"]

        self.assertEqual(result.returncode, 0, findings)
        self.assertEqual([item for item in findings if item["severity"] == "error"], [])

    def test_reply_artifact_flags_review_process_and_vague_phrases(self):
        text = (
            "On my second pass after a trigger sweep, this could be fragile in some edge cases.\n"
            "In v1 I also checked and ruled out the lock path.\n"
        )

        result = run_lint(text, mode="natural", artifact="reply")
        findings = json.loads(result.stdout)["files"][0]["findings"]
        by_rule = {(item["rule"], item["severity"]) for item in findings}

        self.assertEqual(result.returncode, 0)
        self.assertIn(("iteration-history", "review"), by_rule)
        self.assertIn(("vague-review", "review"), by_rule)

    def test_message_over_60_words_is_an_error(self):
        for words, code in ((60, 0), (61, 1)):
            text = "\n".join(["Tried detach on two nodes."] * (words // 5) + ["Fine."] * (words % 5)) + "\n"
            self.assertEqual(run_lint(text, mode="natural", artifact="message").returncode, code, words)

    def test_reply_length_counts_prose_outside_details_but_still_blocks_local_paths(self):
        long_prose = " ".join(["Concrete words here."] * 45) + "\n"
        r_long = run_lint(long_prose, mode="natural", artifact="reply")
        rules_long = {item["rule"] for item in json.loads(r_long.stdout)["files"][0]["findings"]}
        self.assertEqual(r_long.returncode, 0)
        self.assertIn("reply-length", rules_long)

        folded = (
            "The no-record recovery turns a transient NFS error into a terminal refusal.\n\n"
            "<details><summary>Repro</summary>\n\n"
            + " ".join(["repro output token"] * 120)
            + "\n</details>\n"
        )
        r_folded = run_lint(folded, mode="natural", artifact="reply")
        rules_folded = {item["rule"] for item in json.loads(r_folded.stdout)["files"][0]["findings"]}
        self.assertEqual(r_folded.returncode, 0)
        self.assertNotIn("reply-length", rules_folded)

        leaked_in_details = (
            "Short lead.\n\n<details>\nSee /Users/alice/secret.md\n</details>\n"
        )
        r_leaked = run_lint(leaked_in_details, mode="natural", artifact="reply")
        self.assertEqual(r_leaked.returncode, 1)
        self.assertIn(
            ("local-path", "error"),
            {(item["rule"], item["severity"]) for item in json.loads(r_leaked.stdout)["files"][0]["findings"]},
        )


if __name__ == "__main__":
    unittest.main()
