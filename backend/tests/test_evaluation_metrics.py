"""Unit tests for the pure retrieval metric functions — hand-computed
expected values, no infra of any kind."""
from app.evaluation.metrics import hit_rate_at_k, mean, precision_at_k, recall_at_k, reciprocal_rank


class TestRecallAtK:
    def test_all_relevant_found_in_top_k(self):
        assert recall_at_k(["a", "b", "c"], {"a", "b"}, k=3) == 1.0

    def test_half_relevant_found(self):
        assert recall_at_k(["a", "x", "y"], {"a", "b"}, k=3) == 0.5

    def test_none_found(self):
        assert recall_at_k(["x", "y", "z"], {"a", "b"}, k=3) == 0.0

    def test_relevant_item_outside_k_does_not_count(self):
        assert recall_at_k(["x", "y", "a"], {"a"}, k=2) == 0.0

    def test_empty_relevant_set_returns_zero_defensively(self):
        assert recall_at_k(["a", "b"], set(), k=2) == 0.0


class TestPrecisionAtK:
    def test_all_top_k_relevant(self):
        assert precision_at_k(["a", "b"], {"a", "b", "c"}, k=2) == 1.0

    def test_half_top_k_relevant(self):
        assert precision_at_k(["a", "x"], {"a"}, k=2) == 0.5

    def test_none_relevant(self):
        assert precision_at_k(["x", "y"], {"a"}, k=2) == 0.0

    def test_empty_retrieved_list(self):
        assert precision_at_k([], {"a"}, k=5) == 0.0

    def test_fewer_retrieved_than_k_uses_actual_count(self):
        # only 1 item retrieved even though k=5 -> precision is out of 1, not 5
        assert precision_at_k(["a"], {"a"}, k=5) == 1.0


class TestReciprocalRank:
    def test_first_result_is_relevant(self):
        assert reciprocal_rank(["a", "b", "c"], {"a"}) == 1.0

    def test_third_result_is_relevant(self):
        assert reciprocal_rank(["x", "y", "a"], {"a"}) == 1.0 / 3

    def test_no_relevant_result_at_all(self):
        assert reciprocal_rank(["x", "y", "z"], {"a"}) == 0.0

    def test_looks_beyond_top_k_unlike_recall_precision(self):
        # deliberately no k parameter — searches the whole list
        retrieved = [f"x{i}" for i in range(20)] + ["a"]
        assert reciprocal_rank(retrieved, {"a"}) == 1.0 / 21


class TestHitRateAtK:
    def test_hit_within_k(self):
        assert hit_rate_at_k(["a", "x"], {"a"}, k=2) == 1.0

    def test_no_hit_within_k(self):
        assert hit_rate_at_k(["x", "y", "a"], {"a"}, k=2) == 0.0

    def test_multiple_relevant_still_caps_at_one(self):
        assert hit_rate_at_k(["a", "b"], {"a", "b"}, k=2) == 1.0


class TestMean:
    def test_normal_average(self):
        assert mean([1.0, 0.0, 1.0, 0.0]) == 0.5

    def test_empty_list_returns_zero(self):
        assert mean([]) == 0.0

    def test_single_value(self):
        assert mean([0.75]) == 0.75
