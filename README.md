# diff-merge

A line-level Myers diff feeding a three-way text merge with real conflict
detection: disjoint edits combine silently, identical edits on both sides
deduplicate, and only genuinely conflicting edits get flagged.

## Problem

Three-way merge is usually described as "diff base-vs-ours, diff
base-vs-theirs, compare" - which is correct in spirit but hides a real
trap: the two diffs don't have to agree on where their changes begin and
end. If `theirs` replaces a 2-line block as one unit (because that's the
shortest edit script covering both lines) while `ours` only touches the
second of those two lines, there is no way to ask "what did theirs do to
just that second line" - the replacement maps the whole 2-line block to
new content as a unit, not line-by-line. Slicing at the finer boundary one
diff happens to use, but the other does not, produces a sub-range that
doesn't correspond to anything in the wider diff's own op list.

## Decisions worth knowing

- **Hunks are formed by transitively merging every touching or
  overlapping changed region from either side**, not by splitting on the
  raw union of both diffs' op boundaries. Extending a hunk to the full
  extent of every op that overlaps it means a hunk is always exactly one
  of a diff's own ops (or several merged together) - never a slice
  narrower than what either diff actually changed, so "what did this side
  do to this hunk" always has a real answer.
- **Myers' algorithm, not `difflib`'s heuristic matcher**, computes the
  two diffs. `difflib.SequenceMatcher` optimizes for "looks good to a
  human" and can make different, heuristic choices about which lines
  match on ambiguous/repeated input - which would make the two diffs'
  alignment on base line numbers unpredictable. The guaranteed-minimal,
  deterministic Myers edit script keeps that alignment consistent.
- **Three outcomes look alike and are not confused**: only one side
  changing a hunk is not a conflict (take that side); both sides changing
  a hunk to the *same* content is not a conflict (take it once, not
  duplicated); only an actual difference between two real changes is
  flagged.
- **`rendered()` is a pure view over `result.lines` and `result.conflicts`
  with git-style markers, not a second source of truth** - it cannot
  disagree with `result.clean` or the conflict list, because it is
  generated from exactly the same `Conflict` objects.

## Usage

```python
from diff_merge import merge

base = ["host = localhost", "port = 8080", "timeout = 30"]
ours = ["host = localhost", "port = 9090", "timeout = 30"]
theirs = ["host = 0.0.0.0", "port = 7070", "timeout = 30"]

result = merge(base, ours, theirs)
result.clean          # False - both sides changed line 2 (and 1) differently
result.conflicts       # [Conflict(...)]
result.rendered()      # git-style <<<<<<< / ======= / >>>>>>> markers
```

## Tests

`pytest` (27 tests), fuzzed against thousands of random edit pairs, plus an
end-to-end demo merging a realistic config file three ways.

- **The trap described above was a real bug, not a hypothetical.** The
  first implementation split hunks on the raw union of both diffs' op
  boundaries; a scenario where `theirs` replaced a 2-line block while
  `ours` only changed the second line produced a sub-range lookup that
  matched no op in `theirs`' diff, which the code then silently treated
  as "theirs made no change here" - **dropping the conflict entirely and
  reverting that line to its original base content**, a worse failure
  than merely missing a conflict. Fixed by reworking hunk formation to
  the transitive-merge approach described above.
  `test_overlapping_but_misaligned_change_ranges_still_conflict` is the
  regression test for exactly this case.
- **A zero-width insertion op at a hunk boundary was silently skipped.**
  The intersection test `op.a_end <= start` is true whenever a pure
  insertion sits exactly at `start == end` (a hunk that is itself just an
  insertion point), discarding the insertion instead of including it.
  Caught by `test_insertion_only_on_one_side` and
  `test_both_sides_insert_different_content_at_the_same_point`. Fixed
  with an explicit inclusive check for zero-width ops.
- The Myers backtrack itself was wrong on the first attempt (an off-by-one
  stopped the backward walk one step early and patched the gap with an
  incorrect separate "leading snake" pass) - caught immediately by manual
  reconstruction checks (`b` rebuilt from `a` + the opcodes didn't match
  `b`) before any pytest test existed, then fixed and confirmed against
  3,000 random sequence pairs.

## Known limitations

- Comparison is by exact line equality; there is no whitespace-insensitive
  or word-level mode.
- A hunk that any two overlapping changes merge into can span an arbitrary
  number of base lines if changes chain together transitively (A overlaps
  B, B overlaps C, ...) - this is correct but can make one conflict's
  context larger than either individual edit.
- No merge-driver concepts (binary files, renames, three-way merge of
  directory trees) - this operates on two lists of strings only.
