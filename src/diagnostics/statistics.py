"""OLS, classical Student-t inference, and Bartlett HAC covariance.

Covariance order is intercept then slope. Holdout errors apply beta only.
"""
from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np


def _beta_fraction(a, b, x):
    """Modified Lentz evaluation of the incomplete-beta continued fraction."""
    tiny, tolerance = 1e-300, 3e-14
    qab, qap, qam = a + b, a + 1, a - 1
    c = 1.0
    d = 1 - qab * x / qap
    if abs(d) < tiny:
        d = tiny
    d = 1 / d
    h = d
    for m in range(1, 10001):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)),
                   -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1 + aa * d
            if abs(d) < tiny:
                d = tiny
            c = 1 + aa / c
            if abs(c) < tiny:
                c = tiny
            d = 1 / d
            delta = d * c
            h *= delta
        if abs(delta - 1) <= tolerance:
            return h
    raise ArithmeticError("Incomplete-beta continued fraction did not converge")


def regularized_beta(x, a, b):
    if not all(math.isfinite(v) for v in (x, a, b)) or a <= 0 or b <= 0 or not 0 <= x <= 1:
        raise ValueError("Require finite a,b>0 and 0<=x<=1")
    if x in (0, 1):
        return float(x)
    factor = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                      + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        answer = factor * _beta_fraction(a, b, x) / a
    else:
        answer = 1 - factor * _beta_fraction(b, a, 1 - x) / b
    return min(1.0, max(0.0, answer))


def student_t_two_sided_p(statistic, df):
    if not math.isfinite(df) or df <= 0 or math.isnan(statistic):
        raise ValueError("Require df>0 and non-NaN statistic")
    if math.isinf(statistic):
        return 0.0
    return regularized_beta(df / (df + statistic * statistic), df / 2, .5)


def student_t_cdf(value, df):
    tail = student_t_two_sided_p(value, df) / 2
    return tail if value < 0 else 1 - tail


def student_t_ppf(probability, df):
    if not 0 < probability < 1 or not math.isfinite(df) or df <= 0:
        raise ValueError("Require 0<p<1 and finite df>0")
    if probability == .5:
        return 0.0
    if probability < .5:
        return -student_t_ppf(1 - probability, df)
    target, low, high = 2 * (1 - probability), 0.0, 1.0
    while student_t_two_sided_p(high, df) > target:
        high *= 2
        if not math.isfinite(high):
            raise ArithmeticError("Cannot bracket Student-t quantile")
    for _ in range(100):
        mid = (low + high) / 2
        if student_t_two_sided_p(mid, df) > target:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def _vectors(x, y, minimum=3):
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if x.ndim != 1 or y.ndim != 1 or x.shape != y.shape or len(x) < minimum:
        raise ValueError("Require equal-length one-dimensional observations")
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Non-finite observations cannot enter estimation")
    return x, y


def coefficients(x, y):
    """Centered intercept/slope formula, also used for descriptive deletion fits."""
    x, y = _vectors(x, y)
    mx, my = float(np.mean(x)), float(np.mean(y))
    centered = x - mx
    sxx = float(centered @ centered)
    if sxx <= np.finfo(float).eps ** 2 * max(float(x @ x), np.finfo(float).tiny):
        raise ValueError("Singular or numerically constant regressor")
    beta = float(centered @ (y - my) / sxx)
    return my - beta * mx, beta


def _inference(beta, covariance, df, reference):
    variances = np.diag(covariance)
    if not np.isfinite(covariance).all() or np.any(variances < 0):
        raise ArithmeticError("Invalid covariance matrix")
    se = np.sqrt(variances)
    critical = student_t_ppf(.975, df) if reference == "Student_t" else NormalDist().inv_cdf(.975)
    statistic = (beta - 1) / float(se[1]) if se[1] > 0 else None
    p = (student_t_two_sided_p(statistic, df) if reference == "Student_t"
         else math.erfc(abs(statistic) / math.sqrt(2))) if statistic is not None else None
    return {"alpha_se": float(se[0]), "beta_se": float(se[1]),
            "beta_ci95": [beta - critical * float(se[1]), beta + critical * float(se[1])],
            "null_beta": 1.0, "alternative": "two_sided", "statistic": statistic,
            "p_value": p, "critical_975": critical, "reference_distribution": reference,
            "degrees_of_freedom": df if reference == "Student_t" else None,
            "status": "computed" if statistic is not None else "undefined_zero_standard_error"}


def fit_ols(x, y, maxlags=5):
    """OLS with intercept; classical t and corrected Bartlett HAC normal inference.

    HAC lags count consecutive input observations. No prewhitening, calendar-day
    weighting, or lag search. Covariance order is [intercept, slope].
    """
    x, y = _vectors(x, y)
    n, k = len(x), 2
    if isinstance(maxlags, bool) or not isinstance(maxlags, int) or not 0 <= maxlags < n:
        raise ValueError("Require integer 0<=maxlags<n")
    alpha, beta = coefficients(x, y)
    residuals = y - alpha - beta * x
    sse = float(residuals @ residuals)
    sst = float((y - np.mean(y)) @ (y - np.mean(y)))
    mx = float(np.mean(x))
    sxx = float((x - mx) @ (x - mx))
    bread = np.array([[1 / n + mx * mx / sxx, -mx / sxx], [-mx / sxx, 1 / sxx]])
    covariance_ols = sse / (n - k) * bread
    design = np.column_stack((np.ones(n), x))
    scores = design * residuals[:, None]
    meat = scores.T @ scores
    for lag in range(1, maxlags + 1):
        cross = scores[lag:].T @ scores[:-lag]
        meat += (1 - lag / (maxlags + 1)) * (cross + cross.T)
    covariance_hac = n / (n - k) * bread @ meat @ bread
    covariance_hac = (covariance_hac + covariance_hac.T) / 2
    return {"n": n, "k": k, "df_resid": n - k, "alpha": alpha, "beta": beta,
            "r_squared": 1 - sse / sst if sst > 0 else None, "sse": sse,
            "residual_variance": sse / (n - k), "residuals": residuals.tolist(),
            "covariance_order": ["intercept", "slope"],
            "covariance_ols": covariance_ols.tolist(), "covariance_hac": covariance_hac.tolist(),
            "hac_maxlags": maxlags, "hac_correction": n / (n - k),
            "ols": _inference(beta, covariance_ols, n - k, "Student_t"),
            "hac": _inference(beta, covariance_hac, n - k, "standard_normal")}


def holdout_metrics(y, x, beta):
    """Beta-only errors: never subtract the training intercept."""
    x, y = _vectors(x, y, minimum=2)
    if not math.isfinite(beta):
        raise ValueError("Require finite beta")
    errors = y - beta * x
    bias = float(np.mean(errors))
    te = float(np.std(errors, ddof=1))
    rmse = math.sqrt(float(np.mean(errors * errors)))
    return {"n": len(errors), "bias": bias, "te": te, "rmse": rmse,
            "bias_bps": bias * 10000, "te_bps": te * 10000, "rmse_bps": rmse * 10000,
            "te_ddof": 1, "annualized": False,
            "identity_residual": rmse * rmse - (len(errors) - 1) / len(errors) * te * te - bias * bias}
