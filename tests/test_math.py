"""Tests comparing from-scratch Leslie matrix math & queue simulation against NumPy."""

from __future__ import annotations

import numpy as np
import pytest

from math_core import build_leslie, mat_mul, mat_pow, mat_vec_mul, power_iter
from sim_queue import run_sim


def _np_dominant_eigen(mat: np.ndarray) -> tuple[float, np.ndarray]:
    """Compute dominant Perron-Frobenius eigenvalue and L1-normalized eigenvector using numpy.linalg."""
    eigvals, eigvecs = np.linalg.eig(mat)  # eigvals, eigvecs = eigenvalues and column eigenvectors from NumPy
    max_mod = float(np.max(np.abs(eigvals)))
    # Break ties on equal modulus (periodic matrices) by picking the largest real eigenvalue
    candidates = np.where(np.abs(eigvals) >= max_mod - 1e-12, np.real(eigvals), -np.inf)
    idx = int(np.argmax(candidates))
    lam = float(np.real(eigvals[idx]))
    vec = np.real(eigvecs[:, idx])
    if np.sum(vec) < 0:
        vec = -vec
    total = float(np.sum(np.abs(vec)))
    if total > 0.0:
        vec = vec / total
    return lam, vec


def test_build_leslie_3x3_matches_expected() -> None:
    fert = [0.0, 1.5, 0.8]  # fert = fertility rates for 3 age groups
    surv = [0.6, 0.4]  # surv = survival probabilities between age groups
    mat = build_leslie(fert, surv)

    expected = np.array(
        [
            [0.0, 1.5, 0.8],
            [0.6, 0.0, 0.0],
            [0.0, 0.4, 0.0],
        ],
        dtype=float,
    )
    assert np.allclose(np.array(mat), expected)


@pytest.mark.parametrize("years", [0, 1, 2, 5, 10, 25])
def test_mat_pow_3x3_against_numpy(years: int) -> None:
    fert = [0.2, 1.5, 0.8]
    surv = [0.6, 0.4]
    mat = build_leslie(fert, surv)
    np_mat = np.array(mat, dtype=float)

    scratch_pow = mat_pow(mat, years)
    np_pow = np.linalg.matrix_power(np_mat, years)

    assert np.allclose(np.array(scratch_pow), np_pow, atol=1e-9)


@pytest.mark.parametrize(
    "fert,surv",
    [
        ([0.0, 1.5, 0.8], [0.6, 0.4]),     # growing population (lam > 1)
        ([0.0, 0.8, 0.4], [0.5, 0.4]),     # shrinking population (lam < 1)
        ([0.5, 1.0, 0.0], [0.5, 0.5]),     # steady population (lam = 1)
        ([0.0, 0.0, 4.0], [0.5, 0.5]),     # periodic / semelparous 3x3 edge case (lam = 1)
    ],
)
def test_power_iter_3x3_against_numpy_linalg(fert: list[float], surv: list[float]) -> None:
    mat = build_leslie(fert, surv)
    np_mat = np.array(mat, dtype=float)

    lam, vec = power_iter(mat)  # lam, vec = scratch dominant eigenvalue and stable age vector
    np_lam, np_vec = _np_dominant_eigen(np_mat)

    assert np.isclose(lam, np_lam, atol=1e-8)
    assert np.allclose(np.array(vec), np_vec, atol=1e-7)
    assert np.isclose(sum(vec), 1.0, atol=1e-9)


def test_single_age_group_1x1_edge_case() -> None:
    mat = build_leslie([1.25], [])
    lam, vec = power_iter(mat)

    assert mat == [[1.25]]
    assert np.isclose(lam, 1.25, atol=1e-9)
    assert np.allclose(vec, [1.0], atol=1e-9)
    assert np.allclose(mat_pow(mat, 4), [[1.25**4]], atol=1e-9)


def test_zero_fertility_nilpotent_edge_case() -> None:
    mat = build_leslie([0.0, 0.0, 0.0], [0.5, 0.5])
    lam, vec = power_iter(mat)

    assert lam == 0.0
    assert vec == [0.0, 0.0, 0.0]
    assert np.allclose(mat_pow(mat, 3), np.zeros((3, 3)))


def test_mat_pow_years_one_returns_copy() -> None:
    mat = build_leslie([0.0, 1.2], [0.5])
    pow1 = mat_pow(mat, 1)
    pow1[0][0] = 999.0
    assert mat[0][0] == 0.0


def test_sim_50_years_no_harvest_matches_numpy() -> None:
    pop = [100.0, 60.0, 30.0]
    fert = [0.0, 1.5, 0.8]
    surv = [0.6, 0.4]

    res = run_sim(pop=pop, fert=fert, surv=surv, harv=0.0, harv_age=2, years=50)
    history = res["history"]
    assert len(history) == 51  # year 0 through year 50

    np_mat = np.array(res["mat"], dtype=float)
    np_pop_50 = np.linalg.matrix_power(np_mat, 50) @ np.array(pop, dtype=float)
    scratch_pop_50 = np.array(history[-1]["pop"], dtype=float)

    assert np.allclose(scratch_pop_50, np_pop_50, rtol=1e-9, atol=1e-9)
    assert np.isclose(sum(history[-1]["shares"]), 1.0, atol=1e-9)
    assert all(row["harv_taken"] == 0.0 for row in history)


def test_sim_50_years_with_harvest_converges_to_effective_eigenvector() -> None:
    pop = [120.0, 80.0, 40.0]
    fert = [0.0, 1.4, 0.9]
    surv = [0.65, 0.55]
    harv = 0.25  # harv = 25% annual harvest on age group 2
    harv_age = 2

    res = run_sim(pop=pop, fert=fert, surv=surv, harv=harv, harv_age=harv_age, years=50)
    history = res["history"]
    vec = res["vec"]
    lam = res["lam"]

    assert len(history) == 51
    assert history[1]["harv_taken"] > 0.0
    assert np.allclose(np.array(history[-1]["shares"]), np.array(vec), atol=1e-4)

    np_eff = np.array(res["eff_mat"], dtype=float)
    np_lam, np_vec = _np_dominant_eigen(np_eff)
    assert np.isclose(lam, np_lam, atol=1e-8)
    assert np.allclose(np.array(vec), np_vec, atol=1e-7)


def test_sim_extinction_edge_case() -> None:
    res = run_sim(pop=[10.0, 10.0, 10.0], fert=[0.0, 0.0, 0.0], surv=[0.5, 0.5], years=5)
    last = res["history"][-1]
    assert last["total"] == 0.0
    assert last["shares"] == [0.0, 0.0, 0.0]


def test_validation_errors() -> None:
    with pytest.raises(ValueError):
        build_leslie([], [])
    with pytest.raises(ValueError):
        build_leslie([1.0, -0.5], [0.5])
    with pytest.raises(ValueError):
        build_leslie([1.0, 1.0], [1.2])
    with pytest.raises(ValueError):
        build_leslie([1.0, 1.0], [0.5, 0.5])
    with pytest.raises(ValueError):
        mat_pow([[1.0, 0.0], [0.0, 1.0]], -1)
    with pytest.raises(ValueError):
        mat_pow([[1.0, 0.0], [0.0, 1.0]], True)
    with pytest.raises(ValueError):
        mat_pow([[1.0, 2.0, 3.0]], 2)
    with pytest.raises(ValueError):
        mat_vec_mul([[1.0, 2.0]], [1.0])
    with pytest.raises(ValueError):
        mat_mul([[1.0, 2.0]], [[1.0, 2.0]])
    with pytest.raises(ValueError):
        run_sim([10.0, 10.0], [0.0, 1.0], [0.5], harv=1.5)
    with pytest.raises(ValueError):
        run_sim([10.0, 10.0], [0.0, 1.0], [0.5], harv_age=2)
    with pytest.raises(ValueError):
        run_sim([10.0], [0.0, 1.0], [0.5])
    with pytest.raises(ValueError):
        build_leslie([float("nan"), 1.0], [0.5])
    with pytest.raises(ValueError):
        build_leslie([0.0, 1.0], [float("inf")])
    with pytest.raises(ValueError):
        run_sim([10.0, float("nan")], [0.0, 1.0], [0.5])
    with pytest.raises(ValueError):
        run_sim([10.0, 10.0], [0.0, 1.0], [0.5], harv=float("nan"))


def test_sim_rejects_invalid_years():
    with pytest.raises(ValueError):
        run_sim(
            pop=[100, 50],
            fert=[0.0, 1.0],
            surv=[0.5],
            years="invalid"
        )

def test_power_iter_raises_when_not_converged() -> None:
    # Close eigenvalues (1.0 vs 0.9999) cannot converge in 50 iterations
    with pytest.raises(RuntimeError):
        power_iter([[1.0, 0.0], [0.0, 0.9999]], max_iter=50)
