"""Rank statistics for figures."""

from stringer.logic.figure_stats import association, bin, quantiles, ranks


def test_quartile_cutoffs_use_observed_values_and_keep_ties_together():
    assert ranks([3, 1, 3, 2]) == [3.5, 1, 3.5, 2]
    assert quantiles([None, 0, 10, 20, 30], [0.25, 0.5, 0.75]) == [7.5, 15, 22.5]
    assert bin(None, [1, 2, 3]) == -1
    assert bin(2, [1, 2, 3]) == 1


def test_three_variable_estimates_compare_the_same_complete_cases_and_suppress_singular_adjustments():
    rows = [{"values": {"x": i, "y": 12 - i, "z": None if i == 0 else i}} for i in range(12)]
    result = association(rows, "x", "y", "z")
    assert result["n"] == 11
    assert result["raw"] == -1
    assert result["xControl"] == 1
    assert result["yControl"] == -1
    assert result["adjusted"] is None
    assert association(rows[:9], "x", "y")["raw"] is None
    assert association(rows, "x", "y")["n"] == 12


def test_partial_rank_correlation_agrees_with_an_independent_least_squares_residual_calculation():
    y = [4, 4, 0, 3, 1, 1, 6, 8, 2, 7, 5, 9]
    z = [2, 5, 2, 10, 3, 1, 6, 8, 7, 4, 9, 0]
    rows = [{"values": {"x": i, "y": v, "z": z[i]}} for i, v in enumerate(y)]
    result = association(rows, "x", "y", "z")
    assert abs(result["adjusted"] - 0.5688273502947856) < 1e-10
