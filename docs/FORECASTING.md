# Forward midpoint and quote comparisons

The forward command connects quote validation, the exact information clock, structural and directional values, market-gap corrections, quote construction and aggregate evaluation. It recalculates the forward comparisons described in Sections 9–11 of the [analysis](../reports/full_analysis.md). It does not read the saved result tables as calculation inputs.

## Run a synthetic example

With Python 3.12 and the packages in `requirements.txt`, run from the repository root:

```sh
python scripts/run_forecast.py --demo --output-dir outputs/forecast-demo
```

This deterministic demonstration generates a complete six-hour synthetic session. The receipt is explicitly marked `synthetic: true`; its results are examples, not the study's empirical estimates. No market-data account is required. Use a new or empty output folder: previous results are never overwritten.

## Recompute from authorised local extracts

```sh
python scripts/run_forecast.py --data-dir /path/to/authorised-inputs --output-dir outputs/forecast-local
```

The directory must contain `ndq.csv`, `nq.csv` and `fx.csv` in the [documented input format](DATA.md). Use the studied session and the full source coverage, including the prior-day R1/R2 reference observations. The parser expects its full CSV header schema, including the numeric-field headers and futures alias field; unavailable optional observations can be blank. Unrelated extracts cannot be made compatible by changing filenames alone.

The study requires all 4,320 valid five-second target labels for each of ASX and Cboe, plus an exact valid futures/FX observation five seconds before every target. Missing or invalid members cause an error; the command does not shrink the sample, interpolate, or fill gaps. Input and configuration hashes are checked again after calculation. Original quote records and individual predictions stay local in memory and are not written to the results folder.

## Clock and arithmetic

The research window is 10:00 inclusive to 16:00 exclusive on the configured Sydney date. Processing uses timezone-aware UTC. At decision time `t`, the target quote labelled `t` is assumed to become available at `t+5s`. The structural predictor uses the hedge quote labelled `t−5s`, assumed available at `t`. Strict market-history features end at label `t−10s`; boundary benchmarks allow label `t−5s`. Boundary results remain separately identified. These availability assumptions are not verified vendor metadata.

The three contiguous two-hour phases contain 1,440 targets each. The final 14:00–16:00 phase is the holdout. Models use the original fallback rules before their required history is available. The `all_targets` scope includes these warmup predictions. The `mature_common` scope excludes the first 361 targets, leaving 3,959; it does not use a different fitted model.

Canonical hedge values retain the original float64-to-Decimal conversion at 17 significant digits. Original NDQ bid/ask strings become exact Decimals after their numeric identity is checked against the validated quote. Pricing, directional hedge-side mapping, cost allocation, and outward tick rounding reuse the existing calculation functions. This boundary matters for values close to a tick threshold.

## Outputs and headline filters

The command writes three aggregate CSVs and `receipt.json`. The receipt records whether inputs are synthetic, the fixed configuration and input hashes, target/model counts, the assumed clock and output hashes. CSV rows describe a model, market and evaluation group; they contain no individual quote timestamps or original source-row numbers.

| File | Contents |
| --- | --- |
| `pricing_metrics.csv` | Bias, MAE, RMSE, mean prediction/target and squared-bias share for forward midpoint models |
| `quote_metrics.csv` | The same measures for quote centre, full spread, bid and ask, before and after tick rounding |
| `quote_error_decomposition.csv` | Centre MSE, one-quarter width MSE, their cross term, and the implied bid/ask MSE |

For the saved holdout midpoint comparisons (tables 68 and 72), select `scope=all_targets`, `group=phase:holdout`, and `unit=bps`. For table 74, also select `rounding=tick`, and compare each quote `measure` separately. For table 80, use the decomposition table with `group=phase:holdout`, `rounding=tick`, and `market_ric=NDQ.AX`; its units are squared AUD per unit. Each holdout comparison has `N=1440` per venue.

| Model identifier | Interpretation |
| --- | --- |
| `P2_F`, `T_F`, `PD_F` | Forward structural value, whole-NAV scaling and directional centre |
| `PM_FIXED`, `PM_ROLL` | Fixed opening-window and rolling historical ASX market-gap corrections |
| `ASX_GAP_STRICT` | Transport the latest strictly available ASX market gap |
| `ASX_LAG_STRICT`, `OWN_LAG_STRICT` | Strict ASX and own-venue midpoint persistence |
| `OWN_LAG_BOUNDARY` | Own-venue midpoint persistence at the decision boundary |
| `Q1_P2`, `Q1_PM_ROLL` | Supplied hedge spreads around structural or rolling-gap centres |
| `QE_MARGINAL_PM_ROLL` | Rolling-gap centre without fixed or variable creation fees |
| `QM_ROLL_PM_ROLL` | Rolling-gap centre with a rolling observed market width |
| `OWN_QUOTE_STRICT` | Strict own-venue bid/ask persistence |

For example, read the holdout midpoint table in Python:

```python
import pandas as pd

metrics = pd.read_csv('outputs/forecast-local/pricing_metrics.csv')
comparison = metrics.loc[
    metrics['scope'].eq('all_targets')
    & metrics['group'].eq('phase:holdout')
    & metrics['unit'].eq('bps'),
    ['market_ric', 'model', 'N', 'Bias', 'MAE', 'RMSE'],
]
print(comparison.to_string(index=False))
```

For a programmatic aggregate run:

```python
from src.forecasting.pipeline import run_forecast

result = run_forecast(demo=True)  # no output files requested
print(result['receipt'])
```

The lower-level `build_forward_panel(canonical, aligned, decimal_config)` accepts the canonical and aligned DataFrames from `build_intraday_tables`. It returns the validated in-memory Decimal panel consumed by `build_predictions` and `build_quotes`. `evaluate_forecasts(panel, predictions, quotes)` returns the three aggregate record lists. The command is the supported route when these intermediate details are unnecessary.

## Verification and limits

A local run with the authorised study extracts was compared with every numeric headline and sample-count field in saved tables 68, 72, 74 and 80: 180 comparisons passed at absolute tolerance `5e-12`, with a largest absolute difference of `1.78e-15`. The full panel contained 4,320 labels, 8,640 paired venue observations, 56,160 midpoint-prediction records and 86,400 quote-prediction records. These individual records were used only in memory. This checks the implemented connection and arithmetic; the original extracts remain outside the public repository.

The negative conclusions are retained: the rolling gap correction improves on the structural midpoint in the saved holdout but does not beat strict own-venue persistence. Improved quote centring does not resolve the width mismatch, and a small ask error can reflect cancellation between centre and width errors. This is market-quote prediction under a stated clock, not an observed-NAV validation or a trading-profit test.

Historical return construction and the supplementary pressure/clustering fits remain separate experiments. This command does not refit them. Their saved findings, lower-level APIs and limitations are described in the [reproduction guide](REPRODUCIBILITY.md) and [diagnostic notes](../src/diagnostics/README.md).
