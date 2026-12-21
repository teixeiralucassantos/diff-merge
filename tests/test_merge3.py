import random

from diff_merge.merge3 import Conflict, merge


def _flatten(result):
    return [x for x in result.lines if not isinstance(x, Conflict)]


class TestNoConflicts:
    def test_no_changes_at_all(self):
        base = ["a", "b", "c"]
        result = merge(base, list(base), list(base))
        assert result.clean
        assert result.lines == base

    def test_only_ours_changed(self):
        base = ["a", "b", "c"]
        result = merge(base, ["a", "X", "c"], list(base))
        assert result.clean
        assert result.lines == ["a", "X", "c"]

    def test_only_theirs_changed(self):
        base = ["a", "b", "c"]
        result = merge(base, list(base), ["a", "X", "c"])
        assert result.clean
        assert result.lines == ["a", "X", "c"]

    def test_disjoint_changes_both_taken(self):
        base = ["a", "b", "c", "d"]
        ours = ["a", "X", "c", "d"]
        theirs = ["a", "b", "c", "Y"]
        result = merge(base, ours, theirs)
        assert result.clean
        assert result.lines == ["a", "X", "c", "Y"]

    def test_identical_change_on_both_sides_is_not_a_conflict(self):
        base = ["a", "b", "c"]
        ours = theirs = ["a", "X", "c"]
        result = merge(base, list(ours), list(theirs))
        assert result.clean
        assert result.lines == ["a", "X", "c"]

    def test_identical_insertion_at_the_same_point_is_not_a_conflict(self):
        base = ["a", "b"]
        result = merge(base, ["a", "NEW", "b"], ["a", "NEW", "b"])
        assert result.clean
        assert result.lines == ["a", "NEW", "b"]

    def test_insertion_only_on_one_side(self):
        base = ["a", "b"]
        result = merge(base, ["a", "NEW", "b"], list(base))
        assert result.clean
        assert result.lines == ["a", "NEW", "b"]

    def test_both_sides_delete_the_same_line(self):
        base = ["a", "b", "c"]
        result = merge(base, ["a", "c"], ["a", "c"])
        assert result.clean
        assert result.lines == ["a", "c"]


class TestConflicts:
    def test_both_sides_change_the_same_line_differently(self):
        base = ["a", "b", "c"]
        result = merge(base, ["a", "X", "c"], ["a", "Z", "c"])
        assert not result.clean
        assert len(result.conflicts) == 1
        conflict = result.conflicts[0]
        assert conflict.base_lines == ("b",)
        assert conflict.ours_lines == ("X",)
        assert conflict.theirs_lines == ("Z",)

    def test_both_sides_insert_different_content_at_the_same_point(self):
        base = ["a", "b"]
        result = merge(base, ["a", "FOO", "b"], ["a", "BAR", "b"])
        assert not result.clean
        conflict = result.conflicts[0]
        assert conflict.ours_lines == ("FOO",)
        assert conflict.theirs_lines == ("BAR",)

    def test_one_side_deletes_what_the_other_changed(self):
        base = ["a", "b", "c"]
        ours = ["a", "c"]  # deleted "b"
        theirs = ["a", "X", "c"]  # changed "b" to "X"
        result = merge(base, ours, theirs)
        assert not result.clean
        conflict = result.conflicts[0]
        assert conflict.ours_lines == ()
        assert conflict.theirs_lines == ("X",)

    def test_rendered_wraps_the_conflict_in_markers(self):
        base = ["a", "b", "c"]
        result = merge(base, ["a", "X", "c"], ["a", "Z", "c"])
        rendered = result.rendered(ours_label="mine", theirs_label="yours")
        assert rendered == [
            "a",
            "<<<<<<< mine",
            "X",
            "=======",
            "Z",
            ">>>>>>> yours",
            "c",
        ]

    def test_rendered_on_a_clean_merge_is_just_the_lines(self):
        base = ["a", "b"]
        result = merge(base, ["a", "X"], list(base))
        assert result.rendered() == result.lines

    def test_overlapping_but_misaligned_change_ranges_still_conflict(self):
        """Regression: 'theirs' replaces a 2-line block as one unit while
        'ours' only touches the second of those two lines. Splitting on
        the raw union of both diffs' op boundaries creates a sub-range
        that is not theirs' own op boundary and silently treats it as
        unchanged; the fix extends the hunk to theirs' full 2-line range
        instead."""
        base = ["host = localhost", "port = 8080", "timeout = 30"]
        ours = ["host = localhost", "port = 9090", "timeout = 30"]
        theirs = ["host = 0.0.0.0", "port = 7070", "timeout = 30"]
        result = merge(base, ours, theirs)
        assert len(result.conflicts) == 1
        conflict = result.conflicts[0]
        assert "port = 9090" in conflict.ours_lines
        assert "port = 7070" in conflict.theirs_lines
        assert result.lines[-1] == "timeout = 30"

    def test_two_separate_conflicts_are_both_reported(self):
        base = ["a", "b", "c", "d", "e"]
        ours = ["X", "b", "c", "d", "Y"]
        theirs = ["Z", "b", "c", "d", "W"]
        result = merge(base, ours, theirs)
        assert len(result.conflicts) == 2


class TestFuzz:
    def _random_edit(self, rng, seq, alphabet):
        seq = list(seq)
        for _ in range(rng.randint(0, 3)):
            kind = rng.choice(["insert", "delete", "substitute"])
            if kind == "insert":
                seq.insert(rng.randint(0, len(seq)), rng.choice(alphabet))
            elif kind == "delete" and seq:
                del seq[rng.randint(0, len(seq) - 1)]
            elif kind == "substitute" and seq:
                seq[rng.randint(0, len(seq) - 1)] = rng.choice(alphabet)
        return seq

    def test_identical_sides_always_merge_clean_to_that_content(self):
        rng = random.Random(42)
        alphabet = ["w", "x", "y", "z"]
        for _ in range(500):
            base = [rng.choice(alphabet) for _ in range(rng.randint(0, 6))]
            ours = self._random_edit(rng, base, alphabet)
            result = merge(base, ours, list(ours))
            assert result.clean
            assert _flatten(result) == ours

    def test_unchanged_side_always_yields_the_other_sides_content(self):
        rng = random.Random(99)
        alphabet = ["w", "x", "y", "z"]
        for _ in range(500):
            base = [rng.choice(alphabet) for _ in range(rng.randint(0, 6))]
            theirs = self._random_edit(rng, base, alphabet)
            result = merge(base, list(base), theirs)
            assert result.clean
            assert _flatten(result) == theirs
