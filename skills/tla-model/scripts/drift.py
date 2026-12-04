#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["tree-sitter>=0.23", "tree-sitter-go>=0.23", "tree-sitter-rust>=0.23"]
# ///
"""Which code a model cites changed since it was written: functions, constants and types, by name.

  scripts/drift.py suggest SPEC_DIR [--repo DIR] [--doc FILE ...]   map citations to SYMBOLS lines
  scripts/drift.py check SPEC_DIR ... [--repo DIR] [--target REF]   compare each listed item

SPEC_DIR holds MODELED (`rev=<commit or PR head the model read>`, then one code path per line, `#`
comments) and SYMBOLS. --repo is the code's git checkout (default: the one SPEC_DIR is in).

The spec's documents are the .md and .tla files directly in SPEC_DIR: the brief, the report or a
separate delta ledger, an atomicity audit.

check: compare each SYMBOLS item's syntax tree at MODELED's `rev` and at --target (default HEAD),
ignoring comments and layout: a moved or re-commented function is `same`, a changed body or string
literal is `changed`, a renamed or deleted one is `gone`. A `path::Name` the documents cite that
SYMBOLS lacks is `uncited`: no check covers it. A cited item absent at `rev` (code added since, or a
path that names no file there) is `not at rev` once listed: re-read the model against the newer code
and move `rev`, or correct the path. Exit 1 when anything is not `same`.

suggest: map the citations in the spec's documents (or --doc files) to the named items at `rev`, and
print SYMBOLS lines to review. A `path::Name` citation names its item. A `path:line` citation maps
to the items enclosing it; a citation of the comments directly above an item counts as that item. A bare `:N` is taken to cite the last
file named on its line, and an item only bare citations reach is printed with CONFIRM: prose
alternates files within a line, so read each against its sentence. A citation preceded by "PR" cites
a pull request's head, not `rev`, and is skipped.

SYMBOLS has one item per line, `path::Name`: Go `Func`, `Recv.Method`, or a const, var or type
name; Rust `fn`, `Type::fn` (the impl's or trait's type), or a const, static, struct, enum or type
name. `#` starts a comment. Other languages are not parsed.

Exit status: 0 nothing changed, 1 something changed or could not be checked, 3 usage.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import tree_sitter_go
import tree_sitter_rust
from tree_sitter import Language, Node, Parser

PARSERS: dict[str, Parser] = {
    ".go": Parser(Language(tree_sitter_go.language())),
    ".rs": Parser(Language(tree_sitter_rust.language())),
}
FUNCTION_NODES = {"function_declaration", "method_declaration", "function_item"}
# Named items tracked besides functions: Go const/var/type specs, Rust consts, statics and types.
ITEM_NODES = FUNCTION_NODES | {
    "const_spec", "var_spec", "type_spec",
    "const_item", "static_item", "struct_item", "enum_item", "type_item",
}
COMMENT_NODES = {"comment", "line_comment", "block_comment"}
PREFIX_NODES = COMMENT_NODES | {"attribute_item"}  # attached above an item
# Any `file.ext:N`: a citation of a non-code file (a plan, a migration, a spec) ends the
# run of bare `:N` citations that follow a code file, so they are not misattributed to it.
CITATION = re.compile(r"(?P<path>[A-Za-z0-9_./-]+\.[A-Za-z]{1,5})?:(?P<a>\d+)(?:-(?P<b>\d+))?")
# `path.go::Name`, `path.go::Recv.Method`, `path.rs::Type::fn`: the form SKILL.md asks authors to cite.
SYMBOL_CITATION = re.compile(r"(?P<path>[A-Za-z0-9_./-]+\.(?:go|rs))::(?P<name>[A-Za-z_]\w*(?:(?:\.|::)[A-Za-z_]\w*)*)")


@dataclass(frozen=True)
class Function:
    """A named item: a function, or a Go const/var/type spec, or a Rust const/static/type."""

    name: str
    start: int  # 1-based, inclusive
    end: int
    doc_start: int  # start of the comments and attributes directly above it
    digest: str


def text(node: Node | None) -> str:
    return node.text.decode() if node is not None and node.text is not None else ""


def first_type_name(node: Node | None) -> str:
    """The first type identifier under node: `*Manager` -> Manager, `Foo<T>` -> Foo."""
    if node is None:
        return ""
    if node.type == "type_identifier":
        return text(node)
    for child in node.children:
        found = first_type_name(child)
        if found:
            return found
    return ""


def qualified_name(node: Node) -> str:
    name = text(node.child_by_field_name("name"))
    if node.type == "method_declaration":  # Go method: Recv.Method
        return f"{first_type_name(node.child_by_field_name('receiver'))}.{name}"
    if node.type in ("function_item", "const_item", "type_item"):  # Rust: Type::item in an impl or trait
        parent = node.parent
        while parent is not None:
            if parent.type == "impl_item":
                return f"{first_type_name(parent.child_by_field_name('type'))}::{name}"
            if parent.type == "trait_item":
                return f"{text(parent.child_by_field_name('name'))}::{name}"
            if parent.type in FUNCTION_NODES:
                break
            parent = parent.parent
    return name


def in_test_module(node: Node) -> bool:
    parent = node.parent
    while parent is not None:
        if parent.type == "mod_item" and text(parent.child_by_field_name("name")) == "tests":
            return True
        parent = parent.parent
    return False


def leaves(node: Node) -> Iterator[bytes]:
    if node.type in COMMENT_NODES:
        return
    if node.child_count == 0:
        yield node.text or b""
        return
    for child in node.children:
        yield from leaves(child)


def walk(node: Node) -> Iterator[Node]:
    yield node
    for child in node.children:
        yield from walk(child)


def inside_function(node: Node) -> bool:
    """A local const, var, type or nested fn: not a package- or module-level item."""
    parent = node.parent
    while parent is not None:
        if parent.type in FUNCTION_NODES or parent.type == "func_literal":
            return True
        parent = parent.parent
    return False


def doc_start(node: Node) -> int:
    """First line of the comments and attributes directly above node (1-based)."""
    start = node.start_point.row
    prev = node.prev_sibling
    while prev is not None and prev.type in PREFIX_NODES and prev.end_point.row >= start - 1:
        start = prev.start_point.row
        prev = prev.prev_sibling
    return start + 1


class Repo:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._files: dict[tuple[str, str], dict[str, list[Function]] | None] = {}

    def run(self, *args: str) -> str | None:
        r = subprocess.run(["git", "-C", str(self.path), *args], capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def commit(self, ref: str) -> str | None:
        out = self.run("rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
        return out.strip() if out else None

    def functions(self, ref: str, path: str) -> dict[str, list[Function]] | None:
        """Every function in path at ref, by qualified name; None if the file is absent."""
        key = (ref, path)
        if key not in self._files:
            self._files[key] = self._index(ref, path)
        return self._files[key]

    def _index(self, ref: str, path: str) -> dict[str, list[Function]] | None:
        parser = PARSERS.get(Path(path).suffix)
        if parser is None:
            return None
        r = subprocess.run(["git", "-C", str(self.path), "show", f"{ref}:{path}"], capture_output=True)
        if r.returncode != 0:
            return None
        out: dict[str, list[Function]] = {}
        for node in walk(parser.parse(r.stdout).root_node):
            if node.type not in ITEM_NODES or in_test_module(node) or inside_function(node):
                continue
            name = qualified_name(node)
            if not name or name.endswith((".", "::")):
                continue
            # A Go spec's comments sit above its declaration when it is the only spec.
            anchor = node.parent if node.type.endswith("_spec") and node.parent is not None and node.parent.named_child_count == 1 else node
            digest = hashlib.sha256(b"\0".join(leaves(node))).hexdigest()[:12]
            fn = Function(name, node.start_point.row + 1, node.end_point.row + 1, doc_start(anchor), digest)
            out.setdefault(fn.name, []).append(fn)
        return out


def read_modeled(component: Path) -> str | None:
    for line in (component / "MODELED").read_text().splitlines():
        if line.startswith("rev="):
            return line.removeprefix("rev=").strip()
    return None


def read_symbols(component: Path) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for raw in (component / "SYMBOLS").read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            path, _, name = line.partition("::")
            out.append((path, name))
    return out


def spec_docs(spec_dir: Path) -> list[Path]:
    """The documents that cite code: every .md and .tla file directly in spec_dir, wherever the ledger is kept."""
    return sorted(d for d in [*spec_dir.glob("*.md"), *spec_dir.glob("*.tla")] if d.is_file())


def cites_pr(line: str, start: int) -> bool:
    """A citation preceded by "PR" (or "PR:") cites a pull request's head, not `rev`."""
    return line[max(0, start - 5) : start].rstrip("`: ").endswith("PR")


def symbol_citations(docs: list[Path]) -> dict[tuple[str, str], list[str]]:
    """Each `path::Name` the documents cite at `rev`, as written, with where: `doc:line`."""
    found: dict[tuple[str, str], list[str]] = {}
    for doc in docs:
        for lineno, line in enumerate(doc.read_text().splitlines(), 1):
            for m in SYMBOL_CITATION.finditer(line):
                if not cites_pr(line, m.start()):
                    found.setdefault((m.group("path"), m.group("name")), []).append(f"{doc.name}:{lineno}")
    return found


def listed(path: str, name: str, symbols: list[tuple[str, str]]) -> bool:
    """A citation may shorten the path (`a.go::F` for `p/a.go::F`); SYMBOLS holds the full one."""
    return any(n == name and (p == path or p.endswith("/" + path)) for p, n in symbols)


def lines(fns: list[Function]) -> str:
    return ",".join(f"{f.start}-{f.end}" for f in fns)


def check(repo: Repo, target: str, components: list[Path]) -> int:
    target_commit = repo.commit(target)
    if target_commit is None:
        print(f"no ref {target} in {repo.path}", file=sys.stderr)
        return 3
    print(f"code: {repo.path}   target: {target} ({target_commit[:10]})")
    status = 0
    for component in components:
        rev = read_modeled(component)
        if rev is None or repo.commit(rev) is None:
            print(f"{component.name}: revision {rev} is not in {repo.path}")
            status = 1
            continue
        counts: dict[str, int] = {}
        rows: list[str] = []
        symbols = read_symbols(component)
        for path, name in symbols:
            before = repo.functions(rev, path)
            after = repo.functions(target, path)
            old = (before or {}).get(name, [])
            new = (after or {}).get(name, [])
            if before is None:
                verdict = "no file at rev"
            elif len(old) != 1:
                verdict = "not at rev" if not old else "ambiguous at rev"
            elif after is None:
                verdict = "file gone"
            elif len(new) != 1:
                verdict = "gone" if not new else "ambiguous"
            elif old[0].digest == new[0].digest:
                verdict = "same"
            else:
                verdict = "changed"
            counts[verdict] = counts.get(verdict, 0) + 1
            if verdict != "same":
                rows.append(f"    {verdict:<16} {path}::{name}   {lines(old) or '-'} -> {lines(new) or '-'}")
        drifted = bool(rows)
        for (path, name), where in sorted(symbol_citations(spec_docs(component)).items()):
            if not listed(path, name, symbols):
                counts["uncited"] = counts.get("uncited", 0) + 1
                rows.append(f"    {'uncited':<16} {path}::{name}   cited at {', '.join(where)}; not in SYMBOLS")
        summary = ", ".join(f"{n} {v}" for v, n in sorted(counts.items()))
        print(f"{component.name}: rev {rev[:10]}: {summary or 'no SYMBOLS'}")
        for row in rows:
            print(row)
        if rows:
            status = 1
        if drifted:
            print(f"    re-read with: git -C {repo.path} diff {rev[:10]} {target_commit[:10]} -- <path>")
        if counts.get("uncited"):
            print(f"    list each uncited item in {component / 'SYMBOLS'}: drift.py suggest prints the full path")
    return status


def resolve(cited: str, tree: list[str], preferred: set[str]) -> list[str]:
    hits = [p for p in tree if p == cited or p.endswith("/" + cited)]
    if len(hits) > 1:
        # MODELED may list a directory: a file under it is preferred too.
        narrowed = [p for p in hits if p in preferred or any(p.startswith(d.rstrip("/") + "/") for d in preferred)]
        if narrowed:
            return narrowed
    return hits


def suggest(repo: Repo, component: Path, docs: list[Path]) -> int:
    rev = read_modeled(component)
    if rev is None or repo.commit(rev) is None:
        print(f"{component.name}: revision {rev} is not in {repo.path}", file=sys.stderr)
        return 3
    tree = [p for p in (repo.run("ls-tree", "-r", "--name-only", rev) or "").splitlines() if p.endswith((".go", ".rs"))]
    preferred = {
        line.strip()
        for line in (component / "MODELED").read_text().splitlines()
        if line.strip() and not line.startswith(("#", "rev="))
    }
    found: dict[tuple[str, str], list[str]] = {}
    by_name: dict[tuple[str, str], list[str]] = {}
    problems: list[str] = []
    for (cited, name), where in symbol_citations(docs).items():
        hits = resolve(cited, tree, preferred)
        if len(hits) != 1:
            problems.append(f"{'ambiguous' if hits else 'not at rev'}: {cited}::{name} at {', '.join(where)}")
        elif len((repo.functions(rev, hits[0]) or {}).get(name, [])) != 1:
            problems.append(f"no single item {name} in {hits[0]} at rev: {cited}::{name} at {', '.join(where)}")
        else:
            by_name.setdefault((hits[0], name), []).extend(where)
    for doc in docs:
        for lineno, line in enumerate(doc.read_text().splitlines(), 1):
            current: str | None = None
            for m in CITATION.finditer(line):
                where = f"{doc.name}:{lineno}"
                bare = not m.group("path")
                if not bare and Path(m.group("path")).suffix not in PARSERS:
                    current = None
                    continue
                if not bare:
                    if cites_pr(line, m.start()):
                        problems.append(f"skipped (cites a PR head): {m.group(0)} at {where}")
                        current = None
                        continue
                    hits = resolve(m.group("path"), tree, preferred)
                    if len(hits) != 1:
                        problems.append(f"{'ambiguous' if hits else 'not at rev'}: {m.group('path')} at {where}")
                        current = None
                        continue
                    current = hits[0]
                if current is None:
                    continue
                a = int(m.group("a"))
                b = int(m.group("b") or a)
                fns = repo.functions(rev, current) or {}
                enclosing = [f for group in fns.values() for f in group if f.doc_start <= b and a <= f.end]
                if not enclosing:
                    problems.append(f"outside any named item: {current}:{a}-{b} at {where}")
                # A bare `:NNN` is taken to cite the line's last named file; prose can alternate
                # files within one line, so such a citation is marked for a reader to confirm.
                cite = (f"{a}-{b}" if b != a else str(a)) + (f" (bare, {where})" if bare else "")
                for f in enclosing:
                    found.setdefault((current, f.name), []).append(cite)
    print(f"# SYMBOLS suggested for {component.name} from {', '.join(d.name for d in docs)} at rev {rev}")
    for path, name in sorted(found.keys() | by_name.keys()):
        cites = found.get((path, name), [])
        named = sorted({c for c in cites if "bare" not in c}, key=lambda c: int(c.split("-")[0]))
        notes = [f"cited at {', '.join(named)}"] if named else []
        if (path, name) in by_name:
            notes.append(f"named at {', '.join(sorted(set(by_name[path, name])))}")
        if notes:
            print(f"{path}::{name}   # {'; '.join(notes)}")
        else:
            print(f"{path}::{name}   # CONFIRM: only bare citations: {'; '.join(sorted(set(cites)))}")
    for p in problems:
        print(f"suggest: {p}", file=sys.stderr)
    return 0


def code_repo(spec_dir: Path, given: Path | None) -> Repo:
    if given is not None:
        return Repo(given)
    top = subprocess.run(["git", "-C", str(spec_dir), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode != 0:
        print(f"{spec_dir} is not in a git checkout: pass --repo", file=sys.stderr)
        sys.exit(3)
    return Repo(Path(top.stdout.strip()))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("spec_dirs", nargs="+", type=Path)
    c.add_argument("--repo", type=Path)
    c.add_argument("--target", default="HEAD")
    s = sub.add_parser("suggest")
    s.add_argument("spec_dir", type=Path)
    s.add_argument("--repo", type=Path)
    s.add_argument("--doc", type=Path, action="append", default=[])
    args = ap.parse_args()
    if args.cmd == "check":
        dirs: list[Path] = args.spec_dirs
        missing = [d for d in dirs if not ((d / "MODELED").is_file() and (d / "SYMBOLS").is_file())]
        if missing:
            print(f"no MODELED and SYMBOLS in: {', '.join(map(str, missing))}", file=sys.stderr)
            return 3
        return check(code_repo(dirs[0], args.repo), args.target, dirs)
    spec_dir: Path = args.spec_dir
    if not (spec_dir / "MODELED").is_file():
        print(f"no MODELED in {spec_dir}: write `rev=<commit>` and the code paths first", file=sys.stderr)
        return 3
    docs: list[Path] = [d for d in args.doc if d.is_file()] if args.doc else spec_docs(spec_dir)
    return suggest(code_repo(spec_dir, args.repo), spec_dir, docs)


if __name__ == "__main__":
    sys.exit(main())
