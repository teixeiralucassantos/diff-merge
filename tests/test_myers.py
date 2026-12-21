import random

from diff_merge.myers import diff


def _reconstruct_b(a, b, ops):
    out = []
    for op in ops:
        if op.tag == "equal":
            out.extend(a[op.a_start : op.a_end])
        elif op.tag in ("insert", "replace"):
            out.extend(b[op.b_start : op.b_end])
    return out


def _covers_fully(a, b, ops):
    ai = bi = 0
    for op in ops:
        if op.a_start != ai or op.b_start != bi:
            return False
        ai, bi = op.a_end, op.b_end
    return ai == len(a) and bi == len(b)


class TestBasicCases:
    def test_identical_sequences(self):
        ops = diff(["a", "b", "c"], ["a", "b", "c"])
        assert len(ops) == 1
        assert ops[0].tag == "equal"
        assert (ops[0].a_start, ops[0].a_end) == (0, 3)
        assert (ops[0].b_start, ops[0].b_end) == (0, 3)

    def test_empty_to_empty(self):
        assert diff([], []) == []

    def test_insert_into_empty(self):
        ops = diff([], ["a", "b"])
        assert len(ops) == 1
        assert ops[0].tag == "insert"

    def test_delete_everything(self):
        ops = diff(["a", "b"], [])
        assert len(ops) == 1
        assert ops[0].tag == "delete"

    def test_single_substitution_becomes_replace(self):
        ops = diff(["a", "b", "c"], ["a", "x", "c"])
        tags = [op.tag for op in ops]
        assert tags == ["equal", "replace", "equal"]


class TestReconstruction:
    def test_reconstructs_b_from_a_and_ops(self):
        a, b = ["a", "b", "c", "d"], ["a", "c", "d", "e"]
        ops = diff(a, b)
        assert _reconstruct_b(a, b, ops) == b

    def test_covers_both_sequences_fully_with_no_gaps(self):
        a, b = ["x", "y", "x", "y"], ["y", "x", "y", "x"]
        ops = diff(a, b)
        assert _covers_fully(a, b, ops)

    def test_reconstruction_with_repeated_elements(self):
        a, b = ["x", "y", "x", "y"], ["y", "x", "y", "x"]
        ops = diff(a, b)
        assert _reconstruct_b(a, b, ops) == b


class TestFuzz:
    def test_random_pairs_reconstruct_and_cover_fully(self):
        rng = random.Random(7)
        alphabet = ["a", "b", "c"]
        for _ in range(500):
            a = [rng.choice(alphabet) for _ in range(rng.randint(0, 8))]
            b = [rng.choice(alphabet) for _ in range(rng.randint(0, 8))]
            ops = diff(a, b)
            assert _reconstruct_b(a, b, ops) == b
            assert _covers_fully(a, b, ops)

    def test_diffing_a_sequence_against_itself_is_all_equal(self):
        rng = random.Random(3)
        for _ in range(100):
            a = [rng.choice("abc") for _ in range(rng.randint(0, 10))]
            ops = diff(a, list(a))
            if a:
                assert all(op.tag == "equal" for op in ops)
            else:
                assert ops == []
