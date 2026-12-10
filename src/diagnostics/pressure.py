"""Lagged futures-pressure prediction with an explicit information clock.

Exact prior, current and future labels are joined without filling gaps.
Functions accept canonical quotes or prepared DataFrames; no files are read.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MODELS = ("zero", "train_mean", "ar1", "ar1_plus_lagged_pressure", "pressure_full_transfer")
BAR = pd.Timedelta(seconds=5)


def iso(value):
    return pd.Timestamp(value).isoformat().replace("+00:00", "Z")


def build_dataset(canonical, time_config, nq_ric="NQc1"):
    """Return all origin labels and purpose-specific eligibility, not a new cleaning rule."""
    date = time_config["target_date_sydney"]
    zone = time_config["display_and_log_timezone"]
    boundary = lambda clock: pd.Timestamp(f"{date} {clock}", tz=zone).tz_convert("UTC")
    start, split, end = map(boundary, ("10:00:00", "14:00:00", "16:00:00"))
    q = canonical.loc[canonical["ric"].eq(nq_ric)].copy().set_index("label_time_utc")
    if q.index.has_duplicates or q.index.tz is None:
        raise ValueError("NQ canonical labels must be unique UTC-aware timestamps")
    q = q.sort_index()
    origins = pd.date_range(start, end, freq=BAR, inclusive="left")
    data = pd.DataFrame({"origin_label_utc": origins})
    for prefix, labels in (("prior", origins - BAR), ("current", origins), ("future", origins + BAR)):
        selected = q.reindex(labels)
        data[prefix + "_label_utc"] = labels
        for field in ("source_row", "assumed_available_time", "quote_valid", "depth_valid",
                      "bid", "ask", "mid", "bid_size", "ask_size"):
            data[prefix + "_" + field] = selected[field].to_numpy()
        data[prefix + "_present"] = selected["source_row"].notna().to_numpy()

    data["decision_time_utc"] = origins + BAR
    for prefix in ("prior", "current", "future"):
        actual = pd.to_datetime(data[prefix + "_assumed_available_time"], utc=True)
        data[prefix + "_assumed_available_time"] = actual
        expected = pd.to_datetime(data[prefix + "_label_utc"], utc=True) + BAR
        present = data[prefix + "_present"]
        if not actual[present].equals(expected[present]):
            raise ValueError("Validated availability does not match the fixed +5s protocol")
        data[prefix + "_quote_valid"] = data[prefix + "_quote_valid"].eq(True)
        data[prefix + "_depth_valid"] = data[prefix + "_depth_valid"].eq(True)

    data["split"] = np.where(data["origin_label_utc"] < split, "train", "holdout")
    data["fit_evaluation_boundary_utc"] = pd.to_datetime(
        [split if label < split else end for label in origins], utc=True)
    data["target_available_before_boundary"] = (
        data["future_assumed_available_time"] < data["fit_evaluation_boundary_utc"])
    data["split_boundary_excluded"] = ~data["target_available_before_boundary"]
    data["required_quotes_valid"] = data[[p + "_quote_valid" for p in ("prior", "current", "future")]].all(axis=1)
    data["pressure_depth_valid"] = data["prior_depth_valid"]
    total_size = data["prior_bid_size"] + data["prior_ask_size"]
    data["lagged_imbalance"] = (data["prior_bid_size"] - data["prior_ask_size"]) / total_size.where(total_size > 0)
    data["lagged_pressure_points"] = (data["prior_ask"] - data["prior_bid"]) / 2 * data["lagged_imbalance"]
    data["current_delta_points"] = data["current_mid"] - data["prior_mid"]
    data["future_delta_points"] = data["future_mid"] - data["current_mid"]
    finite = np.isfinite(data[["lagged_pressure_points", "current_delta_points", "future_delta_points"]]).all(axis=1)
    data["finite_inputs_target"] = finite
    data["eligible"] = (data["required_quotes_valid"] & data["pressure_depth_valid"]
                        & finite & data["target_available_before_boundary"])
    data["stability_block"] = "not_holdout"
    for name, left, right in (("14:00-15:00", "14:00:00", "15:00:00"),
                              ("15:00-15:30", "15:00:00", "15:30:00"),
                              ("15:30-16:00", "15:30:00", "16:00:00")):
        mask = data["origin_label_utc"].ge(boundary(left)) & data["origin_label_utc"].lt(boundary(right))
        data.loc[mask, "stability_block"] = name
    reasons = []
    for row in data.itertuples(index=False):
        reason = []
        if not row.required_quotes_valid:
            reason.append("missing_or_invalid_exact_prior_current_future_quote")
        if not row.pressure_depth_valid:
            reason.append("invalid_strict_prior_depth")
        if not row.finite_inputs_target:
            reason.append("nonfinite_feature_or_target")
        if not row.target_available_before_boundary:
            reason.append("future_target_not_available_strictly_before_fit_or_session_boundary")
        reasons.append(";".join(reason))
    data["exclusion_reasons"] = reasons
    valid = data.loc[data["eligible"]]
    if not (valid["prior_assumed_available_time"] < valid["decision_time_utc"]).all():
        raise AssertionError("Pressure is not strictly lagged")
    if not (valid["current_assumed_available_time"] == valid["decision_time_utc"]).all():
        raise AssertionError("Current delta is not known at decision")
    if not (valid["future_assumed_available_time"] > valid["decision_time_utc"]).all():
        raise AssertionError("Target is not future")
    return data


def fit_predictions(data):
    """Fit only pre-split outcomes and predict common eligible rows for every model."""
    valid = data.loc[data["eligible"]].copy()
    train = valid.loc[valid["split"].eq("train")]
    if len(train) < 4 or not valid["split"].eq("holdout").any():
        raise ValueError("Insufficient predeclared train/holdout sample")
    y = train["future_delta_points"].to_numpy(dtype=float)
    coefficients = {"zero": {"intercept_points": 0.0},
                    "train_mean": {"intercept_points": float(y.mean())},
                    "pressure_full_transfer": {"intercept_points": 0.0, "pressure_coefficient": 1.0}}
    valid["prediction_zero_points"] = 0.0
    valid["prediction_train_mean_points"] = y.mean()
    valid["prediction_pressure_full_transfer_points"] = valid["lagged_pressure_points"]
    for model, fields in (("ar1", ["current_delta_points"]),
                          ("ar1_plus_lagged_pressure", ["current_delta_points", "lagged_pressure_points"])):
        x_train = np.column_stack([np.ones(len(train)), train[fields].to_numpy(dtype=float)])
        x_all = np.column_stack([np.ones(len(valid)), valid[fields].to_numpy(dtype=float)])
        coefficient, _, rank, singular_values = np.linalg.lstsq(x_train, y, rcond=None)
        if rank != x_train.shape[1]:
            raise ValueError(f"Rank-deficient frozen model: {model}")
        valid["prediction_" + model + "_points"] = x_all @ coefficient
        coefficients[model] = {"intercept_points": float(coefficient[0]),
                               "current_delta_coefficient": float(coefficient[1]),
                               "rank": int(rank), "singular_values": singular_values.tolist()}
        if len(fields) == 2:
            coefficients[model]["pressure_coefficient"] = float(coefficient[2])
    return valid, coefficients


def metric(y, prediction):
    y, prediction = np.asarray(y, float), np.asarray(prediction, float)
    if len(y) == 0:
        raise ValueError("Empty predeclared evaluation group")
    error = prediction - y
    target_sign, predicted_sign = np.sign(y), np.sign(prediction)
    result = {"N": int(len(y)), "bias_points": float(error.mean()),
              "mae_points": float(np.abs(error).mean()), "mse_points2": float(np.mean(error ** 2)),
              "rmse_points": float(np.sqrt(np.mean(error ** 2))),
              "three_class_direction_accuracy": float(np.mean(target_sign == predicted_sign))}
    for value, name in ((-1, "down"), (0, "zero"), (1, "up")):
        mask = target_sign == value
        result[name + "_target_N"] = int(mask.sum())
        result[name + "_target_direction_accuracy"] = float(np.mean(predicted_sign[mask] == value)) if mask.any() else None
        result[name + "_predicted_N"] = int((predicted_sign == value).sum())
    return result


def evaluate(predictions):
    records = []
    groups = [(name, predictions.loc[predictions["split"].eq(name)]) for name in ("train", "holdout")]
    holdout = predictions.loc[predictions["split"].eq("holdout")]
    groups.extend((block, holdout.loc[holdout["stability_block"].eq(block)])
                  for block in ("14:00-15:00", "15:00-15:30", "15:30-16:00"))
    for group, frame in groups:
        for model in MODELS:
            records.append({"group": group, "model": model,
                            **metric(frame["future_delta_points"], frame["prediction_" + model + "_points"])})
    metrics = pd.DataFrame(records)
    lookup = metrics.set_index(["group", "model"])
    deltas = []
    for group, _ in groups:
        inc = lookup.loc[(group, "ar1_plus_lagged_pressure")]
        ar = lookup.loc[(group, "ar1")]
        zero = lookup.loc[(group, "zero")]
        deltas.append({"group": group, "N": int(inc["N"]),
                       "incremental_minus_ar_mse_points2": float(inc["mse_points2"] - ar["mse_points2"]),
                       "incremental_minus_zero_mse_points2": float(inc["mse_points2"] - zero["mse_points2"])})
    comparisons = pd.DataFrame(deltas)
    hold = comparisons.loc[comparisons["group"].eq("holdout")].iloc[0]
    blocks = comparisons.loc[~comparisons["group"].isin(["train", "holdout"])]
    assert int(blocks["N"].sum()) == len(holdout)
    gate = {"holdout_rmse_better_than_ar": bool(hold["incremental_minus_ar_mse_points2"] < 0),
            "holdout_rmse_better_than_zero": bool(hold["incremental_minus_zero_mse_points2"] < 0),
            "stability_blocks_better_than_ar": int((blocks["incremental_minus_ar_mse_points2"] < 0).sum()),
            "required_blocks_better_than_ar": 2,
            "interpretation": "Predeclared exploratory screening, not significance or cross-day validation"}
    gate["passed"] = gate["holdout_rmse_better_than_ar"] and gate["holdout_rmse_better_than_zero"] and gate["stability_blocks_better_than_ar"] >= 2
    gate["interpretation_note"] = "The prespecified exploratory screen is met; this does not establish independently verified performance for pressure-shifted ETF quotes." if gate["passed"] else "The prespecified exploratory screen is not met; pressure-shifted ETF quoting is excluded from the model."
    return metrics, comparisons, gate
