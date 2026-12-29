#!/usr/bin/env python3
"""Advisory checks for avoidable ambiguity and generic technical prose."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable


WORD_RE = re.compile(r"\b[\w]+(?:[-'’][\w]+)*\b", re.UNICODE)
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
TABLE_RE = re.compile(r"^\s*\|.*\|\s*$")
TABLE_DELIMITER_RE = re.compile(r":?-{3,}:?")
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+")
URL_RE = re.compile(r"(?:https?://|mailto:)[^\s)>]+")
INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[([^]]+)]\([^)]+\)")
MARKDOWN_IMAGE_RE = re.compile(r"!\[[^]]*]\([^)]+\)")
AUTOLINK_RE = re.compile(r"<(?:https?://|mailto:)[^>]+>")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->")
IGNORE_MARKER = "<!-- prose-lint-ignore -->"

CONTRACTION_RE = re.compile(
    r"\b(?:can['’]t|won['’]t|don['’]t|doesn['’]t|didn['’]t|isn['’]t|"
    r"aren['’]t|wasn['’]t|weren['’]t|haven['’]t|hasn['’]t|hadn['’]t|"
    r"shouldn['’]t|wouldn['’]t|couldn['’]t|mustn['’]t|I['’]m|you['’]re|"
    r"we['’]re|they['’]re|it['’]s|that['’]s|there['’]s|I['’]ve|you['’]ve|"
    r"we['’]ve|they['’]ve|I['’]ll|you['’]ll|we['’]ll|they['’]ll|I['’]d|"
    r"you['’]d|we['’]d|they['’]d)\b",
    re.IGNORECASE,
)

PHRASE_RULES = (
    (
        "empty-intro",
        re.compile(
            r"\b(?:it is important to note that|it should be noted that|"
            r"it is worth noting that|please note that|as mentioned above|"
            r"as noted above)\b",
            re.IGNORECASE,
        ),
        "remove the empty introduction and state the fact directly",
    ),
    (
        "marketing-claim",
        re.compile(
            r"\b(?:seamless(?:ly)?|world-class|next-generation|revolutionary|"
            r"game-changing|best-in-class|cutting-edge|effortless(?:ly)?|"
            r"battle-tested|enterprise-grade|robust|powerful|instant|"
            r"no[- ]re-explaining|comprehensive|crucial|essential|"
            r"significantly|optimal|intuitive|elegant|lightweight|"
            r"flexible|scalable|thorough(?:ly)?)\b",
            re.IGNORECASE,
        ),
        "replace the quality claim with evidence or a bounded capability",
    ),
    (
        "nominalized-action",
        re.compile(
            r"\b(?:perform an analysis|conduct a review|make a decision|"
            r"provide an explanation|carry out an assessment|"
            r"is responsible for|serves? to|allows? for|"
            r"(?:has|have) the ability to|is able to|"
            r"leverages?|utilizes?|facilitates?)\b",
            re.IGNORECASE,
        ),
        "prefer a direct verb when it preserves the meaning",
    ),
    (
        "wordy-phrase",
        re.compile(
            r"\b(?:in order to|in the event that|due to the fact that|"
            r"in spite of the fact that|at this point in time|prior to|"
            r"for the purpose of|with regard to|in terms of|a large number of|"
            r"the majority of|in a timely manner)\b",
            re.IGNORECASE,
        ),
        "replace the phrase with its one-word form (to, if, because, before, now)",
    ),
    (
        "redundant-modifier",
        re.compile(
            r"\b(?:future plans?|past history|end result|final outcome|"
            r"basic fundamentals|advance planning|completely finished|"
            r"each individual|various different|true facts?|"
            r"important essentials|free gift|added bonus|unexpected surprise)\b",
            re.IGNORECASE,
        ),
        "the modifier repeats the noun; delete it",
    ),
    (
        "announcement",
        re.compile(
            r"\bthis (?:section|document|guide|readme|page|chapter) "
            r"(?:describes|introduces|explains|covers|provides|will)\b",
            re.IGNORECASE,
        ),
        "delete the announcement and state the content",
    ),
    (
        "intensifier",
        re.compile(
            r"\b(?:obviously|undoubtedly|of course|needless to say|simply|"
            r"easily|trivially)\b",
            re.IGNORECASE,
        ),
        "readers assume the opposite; show the step or delete the word",
    ),
)

HEDGE_RE = re.compile(
    r"\b(?:may|might|possibly|perhaps|potentially|probably|likely|"
    r"typically|usually|generally|often|sometimes|occasionally|"
    r"in (?:some|certain|most) cases|tends? to|somewhat|relatively|"
    r"arguably|apparently|seems? to|appears? to)\b",
    re.IGNORECASE,
)

ABSTRACT_SUBJECT_RE = re.compile(
    r"^(?!(?:in|by|with|for|on|at|from|as|under|within|after|before|during|"
    r"according|regardless|instead|because|despite)\b)"
    r"(?:(?:the|this|that|an?|our|its|their|your|such)\s+)?(?:\w+\s+)?"
    r"(\w{4,}(?:tion|sion|ment|ance|ence|ity|ness|ism|ing))\s+(?:of|for|to)\b",
    re.IGNORECASE,
)

# Nouns with these endings that name things, not hidden actions.
THING_NOUNS = frozenset(
    """version section function application documentation extension session
    position option exception permission condition information environment
    department document element equipment argument statement comment segment
    instrument entity identity community security quality quantity priority
    capacity utility facility city string setting mapping encoding""".split()
)

OPENING_SUBORDINATOR_RE = re.compile(
    r"^(?:if|when|whenever|because|although|though|while|since|after|before|"
    r"to|in order to|unless|once|as|given|for|with|without|where|even|"
    r"despite|instead|during|until)\b",
    re.IGNORECASE,
)
MAX_OPENING_WORDS = 10

PERFECT_TENSE_RE = re.compile(
    r"\b(?:has|have|had)\s+(?:already\s+|just\s+|not\s+|never\s+)?"
    r"(?:been|\w+ed|built|done|found|given|gone|held|kept|known|made|"
    r"put|run|seen|sent|set|shown|taken|thrown|written)\b",
    re.IGNORECASE,
)

MAX_PARAGRAPH_SENTENCES = 6

PASSIVE_RE = re.compile(
    r"\b(?:am|is|are|was|were|be|been|being)\s+"
    r"(?:\w+ly\s+)?(?:\w+ed|built|done|found|given|held|kept|known|made|"
    r"put|read|run|seen|sent|set|shown|taken|thrown|written)\b",
    re.IGNORECASE,
)

ABBREVIATIONS = (
    "e.g.",
    "i.e.",
    "etc.",
    "vs.",
    "mr.",
    "mrs.",
    "ms.",
    "dr.",
    "prof.",
)

LOCAL_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:/Users/[^\s)`\"'<>]+|/private/tmp/[^\s)`\"'<>]+|"
    r"/tmp/deep-review/[^\s)`\"'<>]+|~/Local/[^\s)`\"'<>]+)"
)
RE_REVIEWED_AT_RE = re.compile(r"\bRe-reviewed at\b", re.IGNORECASE)
BARE_CHAINED_REF_RE = re.compile(r"(?<!\w)#\d{3,}\s*[,/]\s*#\d{3,}\b")
BARE_BULLET_REF_RE = re.compile(r"^\s*[-*+]\s+#\d{3,}\s*$")
ITERATION_HISTORY_RE = re.compile(
    r"\b(?:in v1|round [2-9]|in the previous revision|originally I|earlier draft)\b",
    re.IGNORECASE,
)
REVIEW_PROCESS_RE = re.compile(
    r"\b(?:trigger sweep|deep[- ]review|second pass|first pass|"
    r"in my (?:first|second|next|earlier) (?:pass|round)|"
    r"after checking \d+ other|also checked and (?:ruled out|dropped|confirmed)|"
    r"pre-PR (?:check|gate)|agent-check)\b",
    re.IGNORECASE,
)
VAGUE_REVIEW_RE = re.compile(
    r"\b(?:(?:may|could|might) cause issues|"
    r"(?:could|might) be (?:fragile|problematic|risky|cleaner)|"
    r"a bit (?:complex|fragile|risky|confusing)|"
    r"(?:in )?some edge cases|worth considering|just a small thought|"
    r"overall looks (?:great|good))\b",
    re.IGNORECASE,
)
MAX_REPLY_WORDS = 120
MAX_MESSAGE_WORDS = 60
DETAILS_OPEN_RE = re.compile(r"<details\b", re.IGNORECASE)
DETAILS_CLOSE_RE = re.compile(r"</details>", re.IGNORECASE)
AUDIT_ASK_HEADER_RE = re.compile(r"^\s*(?:\*\*|__)?Ask:(?:\*\*|__)?\s*", re.IGNORECASE)
AUDIT_TONE_RE = re.compile(
    r"\b(?:what I need from you|so nothing waits on me|that['’]s on me|"
    r"looks like|would need to)\b",
    re.IGNORECASE,
)
HTML_TAG_LINE_RE = re.compile(r"^\s*</?[a-zA-Z][^>]*>\s*$")


@dataclass(frozen=True)
class Finding:
    line: int
    rule: str
    severity: str
    message: str


@dataclass
class Block:
    text: list[str]
    lines: list[int]

    @classmethod
    def empty(cls) -> "Block":
        return cls([], [])

    def add(self, fragment: str, line: int) -> None:
        if self.text:
            self.text.append(" ")
            self.lines.append(line)
        self.text.extend(fragment)
        self.lines.extend([line] * len(fragment))

    def finish(self) -> tuple[str, list[int]] | None:
        raw = "".join(self.text)
        value = raw.strip()
        if not value:
            return None
        left_trim = len(raw) - len(raw.lstrip())
        return value, self.lines[left_trim : left_trim + len(value)]


def _spaces(match: re.Match[str]) -> str:
    return " " * len(match.group(0))


def mask_inline_markdown(line: str) -> str:
    line = HTML_COMMENT_RE.sub(_spaces, line)
    line = MARKDOWN_IMAGE_RE.sub(_spaces, line)
    line = AUTOLINK_RE.sub(_spaces, line)
    line = URL_RE.sub(_spaces, line)
    line = INLINE_CODE_RE.sub(_spaces, line)

    def keep_link_text(match: re.Match[str]) -> str:
        text = match.group(1)
        return text + (" " * (len(match.group(0)) - len(text)))

    return MARKDOWN_LINK_RE.sub(keep_link_text, line)


def prose_blocks(text: str) -> list[tuple[str, list[int]]]:
    lines = text.splitlines()
    blocks: list[tuple[str, list[int]]] = []
    current = Block.empty()
    in_fence: str | None = None
    in_frontmatter = bool(lines and lines[0].strip() == "---")
    in_comment = False

    def flush() -> None:
        nonlocal current
        finished = current.finish()
        if finished:
            blocks.append(finished)
        current = Block.empty()

    for number, raw in enumerate(lines, 1):
        if in_frontmatter:
            if number > 1 and raw.strip() == "---":
                in_frontmatter = False
            continue

        fence = FENCE_RE.match(raw)
        if fence:
            marker = fence.group(1)[0]
            if in_fence is None:
                flush()
                in_fence = marker
            elif marker == in_fence:
                in_fence = None
            continue
        if in_fence is not None:
            continue

        if in_comment:
            if "-->" in raw:
                in_comment = False
            continue
        if "<!--" in raw and "-->" not in raw:
            flush()
            in_comment = True
            continue

        if IGNORE_MARKER in raw:
            flush()
            continue

        if not raw.strip():
            flush()
            continue
        if HEADING_RE.match(raw):
            flush()
            continue
        if TABLE_RE.match(raw):
            flush()
            cells = [cell.strip() for cell in raw.strip().strip("|").split("|")]
            if cells and all(TABLE_DELIMITER_RE.fullmatch(cell.replace(" ", "")) for cell in cells):
                continue
            for cell in cells:
                fragment = mask_inline_markdown(cell).strip()
                if not fragment:
                    continue
                table_block = Block.empty()
                table_block.add(fragment, number)
                finished = table_block.finish()
                if finished:
                    blocks.append(finished)
            continue

        fragment = re.sub(r"^\s*>\s?", "", raw)
        if fragment.startswith("[!"):
            flush()
            continue
        if LIST_RE.match(fragment):
            flush()
            fragment = LIST_RE.sub("", fragment)

        fragment = mask_inline_markdown(fragment).strip()
        if fragment:
            current.add(fragment, number)

    flush()
    return blocks


def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for match in re.finditer(r"[.!?](?:[\"')\]]+)?(?=\s|$)", text):
        end = match.end()
        candidate = text[start:end].rstrip().lower()
        if any(candidate.endswith(abbreviation) for abbreviation in ABBREVIATIONS):
            continue
        if re.search(r"(?:[a-z]\.){2,}$", candidate):
            continue
        left = start
        while left < end and text[left].isspace():
            left += 1
        if left < end:
            spans.append((left, end))
        start = end

    while start < len(text) and text[start].isspace():
        start += 1
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def line_for_offset(line_map: list[int], offset: int) -> int:
    if not line_map:
        return 1
    return line_map[min(offset, len(line_map) - 1)]


def artifact_findings(text: str, artifact: str) -> list[Finding]:
    if artifact == "generic":
        return []

    findings: list[Finding] = []
    lines = text.splitlines()
    in_fence: str | None = None
    in_frontmatter = bool(lines and lines[0].strip() == "---")
    in_comment = False
    in_details = False
    reply_words = 0
    re_reviewed_lines: list[int] = []
    wrap_run: list[tuple[int, int]] = []

    def flush_wrap() -> None:
        nonlocal wrap_run
        if (
            artifact == "pr"
            and len(wrap_run) >= 3
            and all(55 <= length <= 85 for _, length in wrap_run[:-1])
        ):
            findings.append(
                Finding(
                    wrap_run[0][0],
                    "hard-wrap",
                    "error",
                    f"{len(wrap_run)} consecutive lines wrapped around 80 columns; "
                    "put one paragraph per line so GitHub reflows it",
                )
            )
        wrap_run = []

    for number, raw in enumerate(lines, 1):
        if in_frontmatter:
            if number > 1 and raw.strip() == "---":
                in_frontmatter = False
            continue

        fence = FENCE_RE.match(raw)
        if fence:
            flush_wrap()
            marker = fence.group(1)[0]
            if in_fence is None:
                in_fence = marker
            elif marker == in_fence:
                in_fence = None
            continue
        if in_fence is not None:
            continue

        if in_comment:
            if "-->" in raw:
                in_comment = False
            continue
        if "<!--" in raw and "-->" not in raw:
            flush_wrap()
            in_comment = True
            continue
        if IGNORE_MARKER in raw:
            flush_wrap()
            continue

        if DETAILS_OPEN_RE.search(raw):
            flush_wrap()
            in_details = not bool(DETAILS_CLOSE_RE.search(raw))
            continue
        if in_details:
            if DETAILS_CLOSE_RE.search(raw):
                in_details = False
            for match in LOCAL_PATH_RE.finditer(raw):
                findings.append(
                    Finding(
                        number,
                        "local-path",
                        "error",
                        f"local path “{match.group(0)}” is useless to reviewers; delete or replace it",
                    )
                )
            continue

        stripped = raw.strip()
        if not stripped:
            flush_wrap()
            continue

        for match in LOCAL_PATH_RE.finditer(raw):
            findings.append(
                Finding(
                    number,
                    "local-path",
                    "error",
                    f"local path “{match.group(0)}” is useless to reviewers; delete or replace it",
                )
            )

        if artifact == "pr" and RE_REVIEWED_AT_RE.search(raw):
            re_reviewed_lines.append(number)

        masked = mask_inline_markdown(raw)
        if BARE_BULLET_REF_RE.match(masked) or BARE_CHAINED_REF_RE.search(masked):
            findings.append(
                Finding(
                    number,
                    "bare-ref",
                    "review",
                    "gloss each issue/PR number with a short phrase instead of chaining bare refs",
                )
            )

        if artifact in ("pr", "reply"):
            for match in ITERATION_HISTORY_RE.finditer(masked):
                findings.append(
                    Finding(
                        number,
                        "iteration-history",
                        "review",
                        f"“{match.group(0)}” narrates local revisions; write it fresh for the reader",
                    )
                )

        if artifact in ("reply", "message"):
            reply_words += len(WORD_RE.findall(masked))
        if artifact == "reply":
            for match in REVIEW_PROCESS_RE.finditer(masked):
                findings.append(
                    Finding(
                        number,
                        "iteration-history",
                        "review",
                        f"“{match.group(0)}” leaks internal review process; keep only what changes the author's next action",
                    )
                )
            for match in VAGUE_REVIEW_RE.finditer(masked):
                findings.append(
                    Finding(
                        number,
                        "vague-review",
                        "review",
                        f"“{match.group(0)}” is vague; name the exact input, failure, or tradeoff, or cut it",
                    )
                )
            if AUDIT_ASK_HEADER_RE.match(stripped):
                findings.append(
                    Finding(
                        number,
                        "audit-tone",
                        "review",
                        "use a direct peer question ('Can we ...' / 'How about ...') instead of 'Ask:'",
                    )
                )
            for match in AUDIT_TONE_RE.finditer(masked):
                findings.append(
                    Finding(
                        number,
                        "audit-tone",
                        "review",
                        f"“{match.group(0)}” reads like AI/audit filler; replace with direct peer prose",
                    )
                )

        is_plain_prose = (
            not HEADING_RE.match(raw)
            and not TABLE_RE.match(raw)
            and not LIST_RE.match(raw)
            and not raw.lstrip().startswith(">")
            and not HTML_TAG_LINE_RE.match(raw)
            and not URL_RE.fullmatch(stripped)
            and not raw.endswith("  ")
        )
        if is_plain_prose:
            wrap_run.append((number, len(raw.rstrip())))
        else:
            flush_wrap()

    flush_wrap()

    if artifact == "reply" and reply_words > MAX_REPLY_WORDS:
        findings.append(
            Finding(
                1,
                "reply-length",
                "review",
                f"{reply_words} words outside code/<details>; trim to core conclusion and key "
                f"details (aim for <= {MAX_REPLY_WORDS} words) or fold long repros in <details>",
            )
        )

    if artifact == "message" and reply_words > MAX_MESSAGE_WORDS:
        findings.append(
            Finding(
                1,
                "message-length",
                "error",
                f"{reply_words} words; cut to {MAX_MESSAGE_WORDS} or fewer, starting with what the reader already knows",
            )
        )

    for dup_line in re_reviewed_lines[1:]:
        findings.append(
            Finding(
                dup_line,
                "duplicate-head-pin",
                "error",
                f"duplicate 'Re-reviewed at' line (first on line {re_reviewed_lines[0]}); "
                "keep one head pin equal to PR head",
            )
        )

    return findings


def lint_text(text: str, mode: str, artifact: str = "generic") -> list[Finding]:
    findings: list[Finding] = []
    max_words = 20 if mode == "strict" else 25
    length_severity = "error" if mode == "strict" else "review"

    for block_text, line_map in prose_blocks(text):
        spans = sentence_spans(block_text)
        if len(spans) > MAX_PARAGRAPH_SENTENCES:
            findings.append(
                Finding(
                    line_for_offset(line_map, spans[0][0]),
                    "paragraph-length",
                    "review",
                    f"{len(spans)} sentences in one paragraph; split by topic "
                    f"(aim for at most {MAX_PARAGRAPH_SENTENCES})",
                )
            )
        for start, end in spans:
            sentence = block_text[start:end]
            count = len(WORD_RE.findall(sentence))
            if count > max_words:
                findings.append(
                    Finding(
                        line_for_offset(line_map, start),
                        "sentence-length",
                        length_severity,
                        f"{count} words; {mode} mode uses a {max_words}-word review threshold",
                    )
                )
            findings.extend(sentence_findings(sentence, mode, line_for_offset(line_map, start)))

        if mode == "strict":
            for match in re.finditer(";", block_text):
                findings.append(
                    Finding(
                        line_for_offset(line_map, match.start()),
                        "semicolon",
                        "error",
                        "split procedural clauses into separate sentences or steps",
                    )
                )
            for match in CONTRACTION_RE.finditer(block_text):
                findings.append(
                    Finding(
                        line_for_offset(line_map, match.start()),
                        "contraction",
                        "error",
                        "expand contractions in strict procedural text",
                    )
                )
            for match in PERFECT_TENSE_RE.finditer(block_text):
                findings.append(
                    Finding(
                        line_for_offset(line_map, match.start()),
                        "perfect-tense",
                        "review",
                        "prefer a simple tense: “the service stopped”, "
                        "not “the service has stopped”",
                    )
                )

        for rule, pattern, message in PHRASE_RULES:
            for match in pattern.finditer(block_text):
                findings.append(
                    Finding(
                        line_for_offset(line_map, match.start()),
                        rule,
                        "review",
                        message,
                    )
                )

        for match in PASSIVE_RE.finditer(block_text):
            findings.append(
                Finding(
                    line_for_offset(line_map, match.start()),
                    "possible-passive",
                    "review",
                    "name the actor if responsibility matters; keep passive voice when it does "
                    "not, or when it keeps the opening on the previous sentence's topic",
                )
            )

    findings.extend(artifact_findings(text, artifact))
    return sorted(findings, key=lambda item: (item.line, item.rule, item.message))


def sentence_findings(sentence: str, mode: str, line: int) -> list[Finding]:
    findings: list[Finding] = []

    subject = ABSTRACT_SUBJECT_RE.match(sentence)
    if subject and subject.group(1).lower() not in THING_NOUNS:
        findings.append(
            Finding(
                line,
                "abstract-subject",
                "review",
                f"“{subject.group(1)}” is the subject; if it hides an action, "
                "make the doer the subject and the action the verb",
            )
        )

    if OPENING_SUBORDINATOR_RE.match(sentence):
        head, comma, _ = sentence.partition(",")
        if comma:
            opening = len(WORD_RE.findall(head))
            if opening > MAX_OPENING_WORDS:
                findings.append(
                    Finding(
                        line,
                        "long-opening",
                        "review",
                        f"{opening} words before the main clause; make the condition "
                        "its own step or shorten it",
                    )
                )

    hedges = HEDGE_RE.findall(sentence)
    if mode == "strict" and hedges:
        findings.append(
            Finding(
                line,
                "hedge",
                "review",
                f"“{hedges[0]}” leaves the reader guessing; state the condition or the fact",
            )
        )
    elif len(hedges) >= 2:
        findings.append(
            Finding(
                line,
                "stacked-hedge",
                "review",
                f"{len(hedges)} hedges in one sentence ({', '.join(hedges)}); keep one "
                "or name the uncertainty",
            )
        )
    return findings


def read_inputs(paths: Iterable[str]) -> list[tuple[str, str]]:
    inputs: list[tuple[str, str]] = []
    stdin_seen = False
    for value in paths:
        if value == "-":
            if stdin_seen:
                raise ValueError("stdin may be specified only once")
            stdin_seen = True
            inputs.append(("<stdin>", sys.stdin.read()))
            continue
        path = Path(value)
        try:
            inputs.append((value, path.read_text(encoding="utf-8")))
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"cannot read {value}: {exc}") from exc
    return inputs


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Report advisory clarity findings without rewriting prose."
    )
    parser.add_argument("--mode", choices=("strict", "natural"), required=True)
    parser.add_argument(
        "--artifact",
        choices=("generic", "pr", "reply", "message"),
        default="generic",
        help="apply extra PR body, GitHub reply or chat message checks",
    )
    parser.add_argument("--json", action="store_true", help="emit structured output")
    parser.add_argument("paths", nargs="+", metavar="PATH", help="Markdown file or - for stdin")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        inputs = read_inputs(args.paths)
    except ValueError as exc:
        print(f"prose_lint: {exc}", file=sys.stderr)
        return 2

    results: list[dict[str, Any]] = []
    error_count = 0
    for path, text in inputs:
        findings = lint_text(text, args.mode, artifact=args.artifact)
        error_count += sum(finding.severity == "error" for finding in findings)
        results.append(
            {
                "path": path,
                "findings": [asdict(finding) for finding in findings],
            }
        )

    if args.json:
        print(json.dumps({"mode": args.mode, "files": results}, indent=2))
    else:
        for result in results:
            if not result["findings"]:
                print(f"{result['path']}: no findings")
                continue
            for finding in result["findings"]:
                print(
                    f"{result['path']}:{finding['line']}: {finding['severity']} "
                    f"{finding['rule']}: {finding['message']}"
                )

    return 1 if error_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
