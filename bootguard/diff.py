"""Semantic (informational) comparison of two parsed buildfiles.

Changes never affect the exit code; only declared policy checks do.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

from .parser import Block, Buildfile, Entry, Step

_KIND_ORDER = ("target-removed", "target-changed", "target-added", "block-removed", "block-added",
               "step-removed", "step-moved", "step-added", "content-changed")


@dataclass(frozen=True)
class Change:
    kind: str
    subject: str
    baseline_line: int | None
    baseline_text: str | None
    candidate_line: int | None
    candidate_text: str | None


def semantic_diff(baseline: Buildfile, candidate: Buildfile) -> tuple[Change, ...]:
    changes = _target_changes(baseline, candidate) + _block_changes(baseline, candidate)
    return tuple(sorted(changes, key=lambda c: (_KIND_ORDER.index(c.kind), c.subject,
                                                c.baseline_line or 0, c.candidate_line or 0)))


def _first_by_target(doc: Buildfile) -> dict[str, Entry]:
    index: dict[str, Entry] = {}
    for entry in doc.entries:
        index.setdefault(entry.target, entry)
    return index


def _target_changes(baseline: Buildfile, candidate: Buildfile) -> list[Change]:
    base, cand = _first_by_target(baseline), _first_by_target(candidate)
    changes = []
    for target in sorted(set(base) | set(cand)):
        old, new = base.get(target), cand.get(target)
        if new is None:
            changes.append(Change("target-removed", target, old.line, old.text, None, None))
        elif old is None:
            changes.append(Change("target-added", target, None, None, new.line, new.text))
        elif (old.kind, old.source, old.attrs) != (new.kind, new.source, new.attrs):
            changes.append(Change("target-changed", target, old.line, old.text, new.line, new.text))
    return changes


def _block_changes(baseline: Buildfile, candidate: Buildfile) -> list[Change]:
    base = {(b.kind, b.name): b for b in baseline.blocks if b.kind != "inline"}
    cand = {(b.kind, b.name): b for b in candidate.blocks if b.kind != "inline"}
    changes = []
    for key in sorted(set(base) | set(cand)):
        old, new = base.get(key), cand.get(key)
        subject = f"{key[0]} '{key[1]}'"
        if new is None:
            changes.append(Change("block-removed", subject, old.line, old.header, None, None))
        elif old is None:
            changes.append(Change("block-added", subject, None, None, new.line, new.header))
        else:
            changes.extend(_step_changes(subject, old.steps, new.steps))
    changes.extend(_inline_changes(baseline, candidate))
    return changes


def _step_changes(subject: str, old: tuple[Step, ...], new: tuple[Step, ...]) -> list[Change]:
    matcher = SequenceMatcher(a=[s.command for s in old], b=[s.command for s in new], autojunk=False)
    removed: list[Step] = []
    added: list[Step] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("delete", "replace"):
            removed.extend(old[i1:i2])
        if tag in ("insert", "replace"):
            added.extend(new[j1:j2])
    changes = []
    for step in removed:
        partner = next((a for a in added if a.command == step.command), None)
        if partner is not None:
            added.remove(partner)
            changes.append(Change("step-moved", f"{subject}: {step.command}", step.line, step.text,
                                  partner.line, partner.text))
        else:
            changes.append(Change("step-removed", f"{subject}: {step.command}", step.line, step.text, None, None))
    changes.extend(Change("step-added", f"{subject}: {s.command}", None, None, s.line, s.text) for s in added)
    return changes


def _inline_changes(baseline: Buildfile, candidate: Buildfile) -> list[Change]:
    base = {b.target: b for b in baseline.blocks if b.kind == "inline"}
    cand = {b.target: b for b in candidate.blocks if b.kind == "inline"}
    changes = []
    for target in sorted(set(base) & set(cand)):
        old, new = base[target], cand[target]
        old_text, new_text = [t for _, t in old.content], [t for _, t in new.content]
        if old_text == new_text:
            continue
        index = next((i for i, (a, b) in enumerate(zip(old_text, new_text)) if a != b),
                     min(len(old_text), len(new_text)))
        changes.append(Change("content-changed", target, *_content_at(old, index), *_content_at(new, index)))
    return changes


def _content_at(block: Block, index: int) -> tuple[int, str]:
    if index < len(block.content):
        return block.content[index]
    return block.end_line, "}"
