"""Myers' O(ND) shortest-edit-script algorithm, producing diff opcodes.

**Why not just use the standard library's ``difflib``?** It uses a
longest-matching-block heuristic tuned for "looks good to a human", which
can disagree with the *shortest* edit script on ambiguous input (repeated
lines). A three-way merge needs the same two base-comparisons (base-vs-ours,
base-vs-theirs) to align consistently on base line numbers, and the
guaranteed-minimal, deterministic Myers script is what makes that alignment
predictable rather than heuristic-dependent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

__all__ = ["Op", "diff"]


@dataclass(frozen=True)
class Op:
    """One opcode: ``tag`` is one of "equal", "delete", "insert", or
    "replace". ``a_start:a_end`` and ``b_start:b_end`` are half-open index
    ranges into the two sequences that were diffed."""

    tag: str
    a_start: int
    a_end: int
    b_start: int
    b_end: int


def diff(a: Sequence[str], b: Sequence[str]) -> list[Op]:
    """The shortest edit script turning ``a`` into ``b``, as a list of
    ``Op``, covering every index of both sequences exactly once."""
    path = _shortest_edit_path(a, b)
    return _path_to_opcodes(path)


def _shortest_edit_path(
    a: Sequence[str], b: Sequence[str]
) -> list[tuple[int, int, int, int]]:
    """Backtrack Myers' algorithm to a list of (prev_x, prev_y, x, y) moves
    from (0, 0) to (len(a), len(b)), each one either a diagonal "keep"
    step, or a single insert/delete step.
    """
    n, m = len(a), len(b)
    max_d = n + m
    if max_d == 0:
        return []
    trace: list[dict[int, int]] = []
    v: dict[int, int] = {1: 0}
    final_d = max_d
    for d in range(max_d + 1):
        trace.append(dict(v))
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v.get(k - 1, 0) < v.get(k + 1, 0)):
                x = v.get(k + 1, 0)
            else:
                x = v.get(k - 1, 0) + 1
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x += 1
                y += 1
            v[k] = x
            if x >= n and y >= m:
                final_d = d
                break
        else:
            continue
        break

    # trace[d] holds the frontier *before* step d was applied (i.e. the
    # state left over from step d - 1), which is exactly what is needed to
    # find step d's predecessor diagonal - this must include d == 0, where
    # trace[0] is the algorithm's initial frontier, not a special case.
    moves: list[tuple[int, int, int, int]] = []
    x, y = n, m
    for d in range(final_d, -1, -1):
        v_d = trace[d]
        k = x - y
        if k == -d or (k != d and v_d.get(k - 1, 0) < v_d.get(k + 1, 0)):
            prev_k = k + 1
        else:
            prev_k = k - 1
        prev_x = v_d.get(prev_k, 0)
        prev_y = prev_x - prev_k
        # The diagonal "snake" of equal elements, walked backwards.
        while x > prev_x and y > prev_y:
            moves.append((x - 1, y - 1, x, y))
            x, y = x - 1, y - 1
        if d > 0:
            moves.append((prev_x, prev_y, x, y))
            x, y = prev_x, prev_y
    moves.reverse()
    return moves


def _path_to_opcodes(
    path: list[tuple[int, int, int, int]]
) -> list[Op]:
    """Collapse the move-by-move path into runs, then merge an adjacent
    delete-run followed by an insert-run into a single "replace" op - the
    shape every caller of a diff actually wants ("these lines became those
    lines"), rather than "these lines vanished, unrelated new lines
    appeared right after".
    """
    if not path:
        return []
    merged: list[tuple[str, int, int, int, int]] = []
    for prev_x, prev_y, x, y in path:
        if x - prev_x == 1 and y - prev_y == 1:
            tag = "equal"
        elif x - prev_x == 1:
            tag = "delete"
        else:
            tag = "insert"
        if merged and merged[-1][0] == tag:
            last_tag, a_start, _, b_start, _ = merged[-1]
            merged[-1] = (tag, a_start, x, b_start, y)
        else:
            merged.append((tag, prev_x, x, prev_y, y))

    opcodes: list[Op] = []
    index = 0
    while index < len(merged):
        tag, a_start, a_end, b_start, b_end = merged[index]
        if (
            tag == "delete"
            and index + 1 < len(merged)
            and merged[index + 1][0] == "insert"
        ):
            _, _, _, ib_start, ib_end = merged[index + 1]
            opcodes.append(Op("replace", a_start, a_end, ib_start, ib_end))
            index += 2
            continue
        opcodes.append(Op(tag, a_start, a_end, b_start, b_end))
        index += 1
    return opcodes
