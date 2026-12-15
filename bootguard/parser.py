"""Line-oriented parser for a documented subset of QNX SDP 8.0 mkifs buildfiles.

Supported: comments, sticky and local attributes, simple file entries,
target=source mappings, [type=link] entries, inline files, the [virtual=...]
bootstrap block and [+script] startup-script blocks.

This is NOT a full mkifs implementation. Source paths are never resolved
against the host filesystem, nothing found in a buildfile is executed, and
constructs that BootGuard cannot evaluate (includes, computed destinations,
unsupported lines) are recorded as issues so that checks report "unknown"
instead of guessing.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MAX_INPUT_BYTES = 2 * 1024 * 1024
DEFAULT_PREFIX = "proc/boot"  # mkifs default prefix for relative targets in a bootable image

_LINE_SPLIT = re.compile(r"\r\n|\r|\n")
VAR_PATTERN = re.compile(r"\$\{[^}]*\}|\$\([^)]*\)|\$[A-Za-z_][A-Za-z0-9_]*")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_PREPROCESSOR = re.compile(r"^#\s*(if|ifdef|ifndef|elif|else|endif|include|define|undef)\b")


class InputError(ValueError):
    """An input file cannot be read safely (missing, too large, binary, bad encoding)."""


@dataclass(frozen=True)
class Issue:
    line: int
    code: str
    message: str
    text: str


@dataclass(frozen=True)
class Entry:
    target: str
    raw_target: str
    kind: str  # file, link, dir, inline (or another documented type value)
    source: str | None
    attrs: tuple[tuple[str, str], ...]
    line: int
    text: str
    unresolved: bool


@dataclass(frozen=True)
class Step:
    line: int
    text: str
    command: str  # whitespace-normalized command without modifiers or env prefixes
    kind: str  # "command" or "env"


@dataclass(frozen=True)
class Block:
    name: str
    kind: str  # bootstrap, script or inline
    target: str
    line: int
    end_line: int
    header: str
    content: tuple[tuple[int, str], ...]
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Buildfile:
    name: str
    sha256: str
    size: int
    line_count: int
    entries: tuple[Entry, ...]
    blocks: tuple[Block, ...]
    issues: tuple[Issue, ...]
    errors: tuple[Issue, ...]
    lines: tuple[str, ...] = ()

    def entries_at(self, target: str) -> tuple[Entry, ...]:
        return tuple(e for e in self.entries if e.target == target)

    def has_includes(self) -> bool:
        return any(i.code == "include" for i in self.issues)


def has_variable(text: str | None) -> bool:
    return bool(text) and VAR_PATTERN.search(text) is not None


def normalize_command(text: str) -> str:
    return " ".join(text.split())


def load_buildfile(path: Path, display_name: str) -> Buildfile:
    """Read a buildfile from the host safely and parse it."""
    try:
        if not path.is_file():
            raise InputError(f"{display_name}: not a regular file")
        size = path.stat().st_size
        if size > MAX_INPUT_BYTES:
            raise InputError(f"{display_name}: {size} bytes exceeds the {MAX_INPUT_BYTES}-byte limit")
        data = path.read_bytes()
    except OSError as exc:
        raise InputError(f"{display_name}: cannot read ({exc.strerror})") from exc
    return parse_bytes(data, display_name)


def parse_bytes(data: bytes, display_name: str) -> Buildfile:
    """Validate and parse raw buildfile bytes (shared by the CLI and the in-browser showcase)."""
    if len(data) > MAX_INPUT_BYTES:
        raise InputError(f"{display_name}: exceeds the {MAX_INPUT_BYTES}-byte limit")
    if b"\x00" in data:
        raise InputError(f"{display_name}: contains NUL bytes; not a text buildfile")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError(f"{display_name}: not valid UTF-8 (byte {exc.start})") from exc
    return parse_text(text, display_name, hashlib.sha256(data).hexdigest(), len(data))


def parse_text(text: str, name: str, sha256: str | None = None, size: int | None = None) -> Buildfile:
    if text.startswith("﻿"):
        text = text[1:]
    if sha256 is None:
        raw = text.encode("utf-8")
        sha256, size = hashlib.sha256(raw).hexdigest(), len(raw)
    lines = _LINE_SPLIT.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    state = _Parser()
    for number, raw_line in enumerate(lines, start=1):
        state.feed(number, raw_line)
    state.finish()
    issues = state.issues + _duplicate_issues(state.entries)
    return Buildfile(
        name=name,
        sha256=sha256,
        size=size or 0,
        line_count=len(lines),
        entries=tuple(state.entries),
        blocks=tuple(state.blocks),
        issues=tuple(sorted(issues, key=lambda i: (i.line, i.code, i.message))),
        errors=tuple(state.errors),
        lines=tuple(lines),
    )


class _Parser:
    def __init__(self) -> None:
        self.global_attrs: dict[str, str] = {}
        self.entries: list[Entry] = []
        self.blocks: list[Block] = []
        self.issues: list[Issue] = []
        self.errors: list[Issue] = []
        self.open_block: dict | None = None
        self.include_mode = False

    def feed(self, number: int, raw: str) -> None:
        if self.open_block is not None:
            self._feed_block(number, raw)
            return
        stripped = raw.strip()
        if self.include_mode:
            if stripped.replace(" ", "") == "[-include]":
                self.include_mode = False
            elif stripped and not stripped.startswith("#"):
                self._issue(number, "include", "[+include] block entry; included buildfile is not read", raw)
            return
        if not stripped:
            return
        if stripped.startswith("#"):
            if _PREPROCESSOR.match(stripped):
                self._issue(number, "preprocessor", "preprocessor-style directive; treated as unknown", raw)
            return
        self._feed_statement(number, raw, _strip_trailing_comment(stripped))

    def _feed_statement(self, number: int, raw: str, stmt: str) -> None:
        if stmt == "}":
            self.errors.append(Issue(number, "stray-close-brace", "closing brace without an open block", raw))
            return
        try:
            local, rest = _take_attributes(stmt)
        except ValueError as exc:
            self.errors.append(Issue(number, "bad-attribute", str(exc), raw))
            return
        if not rest:
            self._apply_sticky(number, raw, local)
            return
        if local.get("include") == "+":
            self._issue(number, "include", "[+include] of another buildfile; it is not read", raw)
            return
        self._feed_entry(number, raw, rest, local)

    def _apply_sticky(self, number: int, raw: str, local: dict[str, str]) -> None:
        if local.get("include") == "+":
            self.include_mode = True
            self._issue(number, "include", "[+include] block; included buildfiles are not read", raw)
            return
        self.global_attrs = {**self.global_attrs, **local}

    def _feed_entry(self, number: int, raw: str, rest: str, local: dict[str, str]) -> None:
        attrs = {**self.global_attrs, **local}
        left, right = _split_mapping(rest)
        target_raw = _unquote(left.strip())
        if not target_raw or _has_unquoted_space(left.strip()):
            self._issue(number, "unsupported-line", "unrecognized entry syntax", raw)
            return
        target = _resolve_target(target_raw, attrs.get("prefix", DEFAULT_PREFIX))
        unresolved = has_variable(target)
        if unresolved:
            self._issue(number, "unresolved-target", f"computed destination {target_raw!r}", raw)
        if right is not None and right.strip().startswith("{"):
            if right.strip() != "{":
                self._issue(number, "unsupported-line", "inline content on the same line as '{'", raw)
                return
            self._open(number, raw, target_raw, target, attrs, local, unresolved)
            return
        source = _unquote(right.strip()) if right is not None else None
        if right is not None and (not source or _has_unquoted_space(right.strip())):
            self._issue(number, "unsupported-line", "unrecognized source syntax", raw)
            return
        kind = attrs.get("type", "file") or "file"
        if kind == "link" and source is None:
            self._issue(number, "unsupported-line", "[type=link] without a link target", raw)
            return
        self.entries.append(Entry(target, target_raw, kind, source, _attr_tuple(local), number, raw, unresolved))

    def _open(self, number, raw, target_raw, target, attrs, local, unresolved) -> None:
        if attrs.get("script") == "+":
            kind = "script"
        elif "virtual" in attrs:
            kind = "bootstrap"
        else:
            kind = "inline"
            self.entries.append(Entry(target, target_raw, "inline", None, _attr_tuple(local), number, raw, unresolved))
        self.open_block = {"name": target_raw, "kind": kind, "target": target, "line": number,
                           "header": raw, "content": []}

    def _feed_block(self, number: int, raw: str) -> None:
        block = self.open_block
        if raw.strip() == "}":
            content = tuple(block["content"])
            steps = _parse_steps(content) if block["kind"] in ("script", "bootstrap") else ()
            self.blocks.append(Block(block["name"], block["kind"], block["target"], block["line"],
                                     number, block["header"], content, steps))
            self.open_block = None
            return
        block["content"].append((number, raw))
        residue = VAR_PATTERN.sub("", raw.replace("\\\\", "").replace("\\}", ""))
        if "}" in residue:
            self._issue(number, "unescaped-brace",
                        f"unescaped '}}' inside block {block['name']!r}; mkifs requires '\\}}'", raw)

    def finish(self) -> None:
        if self.open_block is not None:
            b = self.open_block
            self.errors.append(Issue(b["line"], "unclosed-block", f"block {b['name']!r} is never closed", b["header"]))
            self.open_block = None

    def _issue(self, number: int, code: str, message: str, raw: str) -> None:
        self.issues.append(Issue(number, code, message, raw))


def _parse_steps(content: tuple[tuple[int, str], ...]) -> tuple[Step, ...]:
    steps = []
    for number, raw in content:
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        while text.startswith("["):
            close = text.find("]")
            if close < 0:
                break
            text = text[close + 1:].lstrip()
        if not text:
            continue  # modifier-only line, applies to later commands
        tokens = text.split()
        index = 0
        while index < len(tokens) and _ENV_ASSIGN.match(tokens[index]):
            index += 1
        if index == len(tokens):
            steps.append(Step(number, raw, normalize_command(text), "env"))
        else:
            steps.append(Step(number, raw, " ".join(tokens[index:]), "command"))
    return tuple(steps)


def _take_attributes(stmt: str) -> tuple[dict[str, str], str]:
    attrs: dict[str, str] = {}
    rest = stmt
    while rest.startswith("["):
        close = rest.find("]")
        if close < 0:
            raise ValueError("unterminated attribute bracket")
        for token in rest[1:close].split():
            if token[0] in "+-" and "=" not in token:
                attrs[token[1:]] = token[0]
            elif "=" in token:
                key, value = token.split("=", 1)
                attrs[key] = value
            else:
                attrs[token] = ""
        rest = rest[close + 1:].lstrip()
    return attrs, rest


def _strip_trailing_comment(stmt: str) -> str:
    in_quote = False
    for index, char in enumerate(stmt):
        if char == '"':
            in_quote = not in_quote
        elif char == "#" and not in_quote and index > 0 and stmt[index - 1] in " \t":
            return stmt[:index].rstrip()
    return stmt


def _split_mapping(text: str) -> tuple[str, str | None]:
    in_quote = False
    for index, char in enumerate(text):
        if char == '"':
            in_quote = not in_quote
        elif char == "=" and not in_quote:
            return text[:index], text[index + 1:]
    return text, None


def _unquote(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] == '"':
        return token[1:-1]
    return token


def _has_unquoted_space(token: str) -> bool:
    if len(token) >= 2 and token[0] == token[-1] == '"':
        return False
    return any(ch.isspace() for ch in token)


def _resolve_target(raw: str, prefix: str) -> str:
    if raw.startswith("/"):
        return str(PurePosixPath(raw))
    if raw.startswith("$"):
        return raw  # a leading variable may expand to an absolute path; keep it verbatim
    base = "/" + prefix.strip("/") if prefix.strip("/") else ""
    return str(PurePosixPath(f"{base}/{raw}"))


def _attr_tuple(attrs: dict[str, str]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted(attrs.items()))


def _duplicate_issues(entries: list[Entry]) -> list[Issue]:
    first_seen: dict[str, Entry] = {}
    issues = []
    for entry in entries:
        earlier = first_seen.get(entry.target)
        if earlier is None:
            first_seen[entry.target] = entry
            continue
        issues.append(Issue(entry.line, "duplicate-destination",
                            f"{entry.target} is also defined at line {earlier.line}; mkifs rejects duplicates "
                            "unless +dupignore applies, and BootGuard does not decide which entry wins",
                            entry.text))
    return issues
