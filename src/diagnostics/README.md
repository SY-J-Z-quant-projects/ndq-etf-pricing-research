# Supplementary diagnostics

These modules expose the calculations behind the historical-beta, lagged-pressure and descriptive-clustering results. They operate on arrays or DataFrames and do not read data files or create outputs.

| Module | Main entry points | Inputs and outputs |
| --- | --- | --- |
| `statistics` | `fit_ols(x, y, maxlags=5)`, `holdout_metrics(y, x, beta)` | Finite, equal-length return arrays. OLS includes an intercept, classical Student-t inference and finite-sample-corrected Bartlett HAC covariance. Holdout errors apply beta only; the fitted intercept is not subtracted. |
| `pressure` | `build_dataset(canonical, time_config)`, `fit_predictions(data)`, `evaluate(predictions)` | Canonical futures quotes with exact five-second labels, availability times and quote/depth validity. Returns explicit eligibility, fitted predictions, group metrics and a prespecified exploratory screen. |
| `clustering` | `build_features(canonical, config)`, `fit_variant(frame, name, columns)`, `build_rules(frame)` | Canonical quotes for both ETF venues, futures and FX. Feature construction returns `(frame, windows, missing_rows)`. Fitting returns labels, metadata and restored centres. |

`pressure.build_dataset` preserves the 10:00–14:00 training and 14:00–16:00 evaluation split in Australia/Sydney. Future outcomes must be available strictly before the fit or session boundary. The pressure feature uses strictly earlier depth, and exact missing intervals are not filled. All five prediction models use the same eligible observations.

Clustering uses eight fixed features: each venue's log spread, log depth and imbalance, plus strictly historical five-minute futures and FX return volatility. Scaling uses training medians and interquartile ranges. Zero-IQR coordinates are removed from fitting, while restored centres retain those coordinates at their training medians. Default K-means settings are `k=3`, `seed=3666`, `n_init=20`, Lloyd iterations, `max_iter=300` and `tol=1e-4`. The seed is part of the reproducible numerical specification.

`group_metrics`, `agreement_tables` and `state_profiles` provide conditional error summaries, label agreement and observed feature profiles. Model errors enter only after feature construction and clustering. Clusters describe this sample; they do not identify causal market states or improve unconditional valuation errors.

The clustering module additionally requires scikit-learn and threadpoolctl. Import the statistics or pressure module directly when only those diagnostics are needed. The public synthetic example and the saved empirical results are different artifacts; running a synthetic example does not reproduce the empirical estimates.

## Runnable synthetic example

From the repository root:

```sh
python -m pip install -r requirements-experiments.txt
python examples/diagnostics_demo.py
```

The example constructs returns and canonical quote DataFrames directly, demonstrates OLS/HAC inference, runs pressure prediction over a full synthetic session and fits a compact clustering example. It checks the information clock and reports explicit synthetic sample counts. The short clustering fixture demonstrates input construction and API behaviour; its fit/transfer split is not the empirical study's full-session design.

Conditional beta valuation is available as `src.pricing.sensitivity.center_delta` and `shifted_quotes`. It keeps costs fixed while shifting the centre; it does not fit beta or define a beta-dependent hedge-size strategy. Prepared-close parsing and calendar-admission helpers are included in [src.analysis.history](../analysis/history.py). Complete EOD ingestion and historical fitting orchestration, along with original market inputs, remain outside the packaged commands. The saved historical estimates remain conditional on their stated source conventions.
