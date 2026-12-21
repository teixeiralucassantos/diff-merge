"""Three-way text merge: combine ``ours`` and ``theirs``, both derived from
``base``, flagging true conflicts rather than silently picking a side.

**A "conflict" is specifically: both sides changed the same base region,
and changed it to something different.** Three cases that look similar but
are not conflicts:

- Only one side changed a region - take that side's change.
- Both sides changed a region to the *same* replacement - take it once, not
  flagged, and not duplicated.
- The two sides' changes are in genuinely disjoint base regions, even if
  those regions are adjacent - each is taken independently.

**Hunks are formed by transitively merging every overlapping or touching
changed region from *either* side**, not by splitting on the raw union of
both diffs' op boundaries. The latter looks reasonable but is wrong: if
``theirs`` replaces base lines 1-3 as one unit and ``ours`` only touches
line 2 of that range, slicing at line 2 produces a sub-range that is not
``theirs``' own op boundary, and a lookup for "what did theirs do to just
this slice" has no answer - the replacement maps the whole 1-3 range to
new content as a unit, not line-by-line. Extending each hunk to the full
extent of every change that overlaps it (from either side) avoids ever
needing to ask that unanswerable question.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .myers import Op, diff

__all__ = ["Conflict", "MergeResult", "merge"]


@dataclass(frozen=True)
class Conflict:
    """A region where ``ours`` and ``theirs`` changed the same base lines
    differently. Indices are into ``base``."""

    base_start: int
    base_end: int
    base_lines: tuple[str, ...]
    ours_lines: tuple[str, ...]
    theirs_lines: tuple[str, ...]


@dataclass
class MergeResult:
    lines: list = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.conflicts

    def rendered(
        self,
        *,
        ours_label: str = "ours",
        theirs_label: str = "theirs",
    ) -> list[str]:
        """``lines``, but with each conflict's region rewritten as
        git-style conflict markers instead of the placeholder this merge
        leaves in ``lines`` at that spot - a renderer, not a second source
        of truth, so it can never disagree with ``conflicts``.
        """
        if self.clean:
            return list(self.lines)
        rendered: list[str] = []
        for item in self.lines:
            if isinstance(item, Conflict):
                rendered.append(f"<<<<<<< {ours_label}")
                rendered.extend(item.ours_lines)
                rendered.append("=======")
                rendered.extend(item.theirs_lines)
                rendered.append(f">>>>>>> {theirs_label}")
            else:
                rendered.append(item)
        return rendered


def merge(
    base: list[str], ours: list[str], theirs: list[str]
) -> MergeResult:
    """Three-way merge of ``ours`` and ``theirs`` against their common
    ``base``.

    ``result.lines`` holds resolved content interleaved with ``Conflict``
    objects at any point that needs one; use ``result.clean`` to check
    whether any exist, and ``result.rendered()`` for marker-annotated text.
    """
    ours_ops = diff(base, ours)
    theirs_ops = diff(base, theirs)
    hunks = _merge_touching_intervals(
        _change_intervals(ours_ops) + _change_intervals(theirs_ops)
    )

    result = MergeResult()
    cursor = 0
    for start, end in hunks:
        if start > cursor:
            result.lines.extend(base[cursor:start])
        ours_changed, ours_content = _assemble(ours_ops, ours, start, end)
        theirs_changed, theirs_content = _assemble(theirs_ops, theirs, start, end)
        _apply(
            result,
            ours_content if ours_changed else None,
            theirs_content if theirs_changed else None,
            base[start:end],
            start,
            end,
        )
        cursor = end
    if cursor < len(base):
        result.lines.extend(base[cursor:])
    return result


def _apply(
    result: MergeResult,
    ours_change: list[str] | None,
    theirs_change: list[str] | None,
    base_segment: list[str],
    start: int,
    end: int,
) -> None:
    if ours_change is None and theirs_change is None:
        result.lines.extend(base_segment)
    elif theirs_change is None:
        result.lines.extend(ours_change)
    elif ours_change is None:
        result.lines.extend(theirs_change)
    elif ours_change == theirs_change:
        result.lines.extend(ours_change)
    else:
        conflict = Conflict(
            base_start=start,
            base_end=end,
            base_lines=tuple(base_segment),
            ours_lines=tuple(ours_change),
            theirs_lines=tuple(theirs_change),
        )
        result.lines.append(conflict)
        result.conflicts.append(conflict)


def _change_intervals(ops: list[Op]) -> list[tuple[int, int]]:
    """Base-index ranges touched by every non-"equal" op, including a
    zero-width ``(p, p)`` for a pure insertion at base position ``p``."""
    return [(op.a_start, op.a_end) for op in ops if op.tag != "equal"]


def _merge_touching_intervals(
    intervals: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    """Collapse ``intervals`` into the minimal set of disjoint ranges such
    that every input interval is fully contained in exactly one output
    range - merging any two that overlap *or touch* (a zero-width
    insertion point at the boundary of a neighboring range counts as
    touching it, since it needs to be resolved together with it).
    """
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged: list[list[int]] = [list(ordered[0])]
    for start, end in ordered[1:]:
        last = merged[-1]
        if start <= last[1]:
            last[1] = max(last[1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def _assemble(
    ops: list[Op], other: list[str], start: int, end: int
) -> tuple[bool, list[str]]:
    """Reconstruct this diff's version of base range ``[start, end)`` by
    walking every op that intersects it (``ops`` fully covers ``base``
    with no gaps, so this always succeeds), clipping "equal" runs to the
    overlap and taking non-"equal" ops whole - they are always fully
    contained in ``[start, end)`` because ``_merge_touching_intervals``
    extended the hunk to cover every op that overlaps it.

    Returns ``(changed, content)``: ``changed`` is ``False`` when every op
    touching the range was "equal", meaning this diff made no change
    here at all - the hunk only exists because the *other* diff changed
    something nearby or inside it.
    """
    content: list[str] = []
    changed = False
    for op in ops:
        if op.a_start == op.a_end:
            # A zero-width op (a pure insertion at one base position)
            # intersects [start, end) when it sits anywhere in the closed
            # range [start, end], including right at either endpoint - the
            # ordinary half-open test below would wrongly exclude it at
            # start == end == op.a_start, since op.a_end <= start is then
            # true by equality.
            if not (start <= op.a_start <= end):
                continue
        elif op.a_end <= start or op.a_start >= end:
            continue
        if op.tag == "equal":
            lo = max(op.a_start, start)
            hi = min(op.a_end, end)
            offset = lo - op.a_start
            content.extend(other[op.b_start + offset : op.b_start + (hi - op.a_start)])
        else:
            changed = True
            content.extend(other[op.b_start : op.b_end])
    return changed, content
