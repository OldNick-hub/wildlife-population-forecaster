"""Pure-Python linear algebra and Leslie matrix helpers."""

from __future__ import annotations

import math

# Math Lead (Prince) note: build_leslie builds the age transition table, mat_pow steps years forward,
# and power_iteration finds growth speed (with an (L + I) shift fallback when periodic cycles loop). 
def _check_non_negative_seq(vals: list[float] | tuple[float, ...], label: str) -> list[float]:
    out = [float(v) for v in vals]
    for v in out:
        if not math.isfinite(v) or v < 0.0:
            raise ValueError(f"{label} must contain finite non-negative values, got {v}")
    return out


def _shape(mat: list[list[float]]) -> tuple[int, int]:
    if not mat or not mat[0]:
        raise ValueError("Matrix cannot be empty")
    cols = len(mat[0])
    if any(len(row) != cols for row in mat):
        raise ValueError("Matrix rows must all have the same length")
    return len(mat), cols


def _check_square(mat: list[list[float]]) -> int:
    rows, cols = _shape(mat)
    if rows != cols:
        raise ValueError("Matrix must be square")
    return rows


def build_leslie(
    fert: list[float] | tuple[float, ...],  # fert: babies per animal each year by age
    surv: list[float] | tuple[float, ...],  # surv: chance of surviving to the next age
) -> list[list[float]]:
    """Build an n x n Leslie matrix from fertility and survival rates."""
    if not fert:
        raise ValueError("fert must contain at least one age group")

    fert_clean = _check_non_negative_seq(fert, "fert")
    surv_clean = _check_non_negative_seq(surv, "surv")

    n = len(fert_clean)
    if len(surv_clean) != n - 1:
        raise ValueError(
            f"surv length ({len(surv_clean)}) must be len(fert) - 1 ({n - 1})"
        )

    for s in surv_clean:
        if s > 1.0:
            raise ValueError(f"surv rates must be between 0 and 1, got {s}")

    mat = [[0.0 for _ in range(n)] for _ in range(n)]
    mat[0] = fert_clean
    for i, s in enumerate(surv_clean):
        mat[i + 1][i] = s
    return mat


def mat_vec_mul(
    mat: list[list[float]],
    vec: list[float] | tuple[float, ...],  # vec: population or share vector
) -> list[float]:
    """Multiply matrix by column vector."""
    _, cols = _shape(mat)
    if len(vec) != cols:
        raise ValueError(f"Vector length ({len(vec)}) must match matrix columns ({cols})")

    return [sum(a * b for a, b in zip(row, vec)) for row in mat]


def mat_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    """Multiply two matrices."""
    rows_a, cols_a = _shape(a)
    rows_b, cols_b = _shape(b)
    if cols_a != rows_b:
        raise ValueError(f"Cannot multiply {rows_a}x{cols_a} by {rows_b}x{cols_b}")

    res = [[0.0 for _ in range(cols_b)] for _ in range(rows_a)]
    for i in range(rows_a):
        for k in range(cols_a):
            aik = a[i][k]
            if aik == 0.0:
                continue
            for j in range(cols_b):
                res[i][j] += aik * b[k][j]
    return res


def mat_pow(
    mat: list[list[float]],
    years: int,  # years: number of projection steps (>= 0)
) -> list[list[float]]:
    """Raise square matrix mat to integer power years via binary exponentiation."""
    if isinstance(years, bool) or not isinstance(years, int) or years < 0:
        raise ValueError(f"years must be a non-negative integer, got {years!r}")

    n = _check_square(mat)
    res = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    base = [[float(x) for x in row] for row in mat]
    exp = years

    while exp > 0:
        if exp & 1:
            res = mat_mul(res, base)
        exp >>= 1
        if exp > 0:
            base = mat_mul(base, base)
    return res


def _rayleigh_lam(mat: list[list[float]], vec: list[float]) -> float:
    raw = mat_vec_mul(mat, vec)
    denom = sum(v * v for v in vec)
    if denom == 0.0:
        return 0.0
    return sum(v * r for v, r in zip(vec, raw)) / denom


def _run_power_loop(
    work_mat: list[list[float]],
    orig_mat: list[list[float]],
    tol: float,
    max_iter: int,
) -> tuple[bool, float, list[float]]:
    n = len(work_mat)
    vec = [1.0 / n for _ in range(n)]  # vec: stable age shares (sums to 1)
    lam = 0.0  # lam: dominant growth rate (lambda)

    for _ in range(max_iter):
        nxt_raw = mat_vec_mul(work_mat, vec)
        norm_l1 = sum(abs(x) for x in nxt_raw)
        if not math.isfinite(norm_l1):
            raise ValueError("Matrix contains non-finite values")
        if norm_l1 == 0.0:
            return True, 0.0, [0.0 for _ in range(n)]

        nxt = [x / norm_l1 for x in nxt_raw]
        new_lam = _rayleigh_lam(orig_mat, nxt)
        diff = max(abs(a - b) for a, b in zip(nxt, vec))

        vec = nxt
        if diff < tol and abs(new_lam - lam) < tol:
            return True, new_lam, vec
        lam = new_lam

    return False, lam, vec


def power_iter(
    mat: list[list[float]],
    tol: float = 1e-10,
    max_iter: int = 5000,
) -> tuple[float, list[float]]:
    """Find dominant eigenvalue (lam) and L1-normalized eigenvector (vec)."""
    n = _check_square(mat)
    if not math.isfinite(tol) or tol <= 0.0:
        raise ValueError("tol must be finite and positive")
    if isinstance(max_iter, bool) or not isinstance(max_iter, int) or max_iter <= 0:
        raise ValueError("max_iter must be a positive integer")

    # Cap plain pass so periodic matrices move quickly to the shifted mat + I pass.
    plain_steps = min(max_iter, max(n, 200))
    converged, lam, vec = _run_power_loop(mat, mat, tol, plain_steps)
    if converged:
        return lam, vec

    # Adding I breaks equal-modulus cycles while keeping the same eigenvectors.
    shifted = [
        [mat[i][j] + (1.0 if i == j else 0.0) for j in range(n)]
        for i in range(n)
    ]
    converged, lam, vec = _run_power_loop(shifted, mat, tol, max_iter)
    if not converged:
        raise RuntimeError(f"power_iter did not converge within {max_iter} iterations")
    return lam, vec
