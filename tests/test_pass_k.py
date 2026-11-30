"""시나리오 단위 pass@1, pass@k, pass^k 테스트."""

from __future__ import annotations

import pytest

from netrunner.contracts import Status
from netrunner.pass_k import format_pass_k, pass_at, pass_hat, pass_k_rows, round_passed


def _rec(scenario, ok, method="A", status=Status.SCORED):
    sc = {"scored_faults": 2, "cause_correct": 2 if ok else 1}
    return {
        "status": status,
        "model": "m",
        "method": method,
        "origin": "fixed",
        "scenario_id": scenario,
        "score": sc if status == Status.SCORED else None,
        "lab_log": [],
    }


def test_estimators_match_any_and_all_when_n_equals_k():
    assert pass_at(3, 1, 3) == 1 and pass_at(3, 0, 3) == 0
    assert pass_hat(3, 3, 3) == 1 and pass_hat(3, 2, 3) == 0


def test_pass_at_k_with_more_attempts_than_k():
    assert pass_at(4, 1, 2) == pytest.approx(0.5)
    assert pass_hat(4, 3, 2) == pytest.approx(0.5)


def test_rows_separate_potential_from_consistency():
    rs = [_rec("a", True)] * 3 + [_rec("b", True), _rec("b", False), _rec("b", False)]
    [row] = pass_k_rows(rs, 3)
    assert row["pass1"] == pytest.approx((1 + 1 / 3) / 2)
    assert row["pass_at_k"] == 1.0  # 두 시나리오 모두 한 번은 성공
    assert row["pass_hat_k"] == 0.5  # 항상 성공한 것은 a뿐


def test_scenarios_with_fewer_attempts_are_left_out_of_pass_k():
    rs = [_rec("a", True)] * 3 + [_rec("b", True)]
    [row] = pass_k_rows(rs, 3)
    assert (row["scenarios"], row["short"]) == (2, 1)
    assert row["pass_at_k"] == 1.0


def test_lab_invalid_round_is_not_an_attempt():
    invalid = _rec("a", True, status=Status.INVALID)
    assert round_passed(invalid) is None
    assert pass_k_rows([invalid], 3) == []


def test_format_includes_k_in_header():
    out = format_pass_k(pass_k_rows([_rec("a", True)] * 3, 3))
    assert "pass@3(상한)" in out and "100%" in out
