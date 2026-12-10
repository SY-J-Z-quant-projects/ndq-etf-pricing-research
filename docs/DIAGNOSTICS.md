# Aggregate diagnostics

The diagnostic command connects the calculations behind the main-study input,
cost, microstructure and venue comparisons. It operates on the contemporaneous
**R0/A0 baseline**, using same-label hedge observations and ETF quotes available
at the label plus five seconds. This is the assumed bar-availability convention,
not the strict-history decision clock used by the [forecast command](FORECASTING.md).

## Run

With the core requirements installed, run from the repository root:

```sh
python scripts/run_diagnostics.py --demo --output-dir outputs/diagnostics-demo
python scripts/run_diagnostics.py --data-dir /path/to/authorised-inputs --output-dir outputs/diagnostics-local
```

Choose one input mode. The demo creates a deterministic synthetic session with
both active and unchanged hedge intervals. Its receipt identifies it as synthetic;
its estimates are not the saved empirical findings. The local-data command reads
`ndq.csv`, `nq.csv` and `fx.csv` using the [documented schema](DATA.md).

Both venues must have all 4,320 valid five-second baseline observations. Missing
or unmatched observations cause an error instead of silently shrinking the
sample. Reference inputs and parameters come from
[research_parameters.json](../config/research_parameters.json). Use a new or
empty output directory; existing results are not overwritten.

For update-conditioned diagnostics, `No. Bids` and `No. Asks` must contain
numeric, non-missing event counts for both ETF venues, futures and FX at every
selected session label. The general input parser permits blank counts, but
this command rejects them because an unknown count cannot be treated as zero.

## Outputs and study coverage

| Output group | Calculation | Saved study coverage |
| --- | --- | --- |
| `microstructure_*.csv` | Quote/depth/trade coverage, distribution statistics, spread frequencies and 15-minute summaries | Sections 2 and 7; tables 41–42 and descriptive context |
| `pricing_bias_decomposition.csv` | Signed error, MSE, squared bias and centred variance | Section 4 valuation-error diagnostics |
| `quote_signed_error_decomposition.csv` | Bid/ask errors decomposed into centre and full-width terms after outward tick rounding | Table 35 cost and endpoint-error diagnostics |
| `venue_segment_metrics.csv`, `opening_sse.csv` | Per-venue segment errors and first-21/24-label contributions to full-day squared error | Section 7 segment diagnostics and table 46 |
| `venue_paired_identity.csv`, `venue_context.csv` | Paired AUD/bps error identities and spread/depth/update context | Section 7 paired-venue interpretation and table 43 |
| `pricing_component_contributions.csv`, `dynamic_hedge_width_contributions.csv` | Controlled valuation-input and Q1–Q0 quote-width changes | Baseline rows underlying table 26 and cost attribution |
| `fixed_fee_comparisons.csv` | One/five/infinite-basket fee dilution and comparison with market widths | Baseline rows underlying tables 37–38 |
| `pricing_ablation.csv`, `pricing_mse_change.csv`, `pricing_economic_scale.csv` | Futures-only, FX-only and joint updates; order-dependent MSE changes; error size in ticks/spreads | Tables 20–22 |
| `hedge_increment.csv`, `hedge_four_way.csv` | Fixed/dynamic futures and FX hedge-cost controls with outward tick rounding | Tables 33–34 |
| `quote_update_coverage.csv`, `quote_update_sensitivity.csv` | Update-counter coverage and error comparisons conditional on hedge updates | Table 47 |

The command produces 21 aggregate CSV files, `metrics.json` and `receipt.json`.
The receipt records input/configuration hashes, sample counts, input mode and
output hashes. Individual source observations, model quotes and paired records
are used in memory and are not written by this command.

These outputs use calculation-oriented schemas. They are not automatic
replacements for all 74 published presentation tables. The baseline command
does not run the entire R0/R1/R2 × A0/A1 scenario grid; the
[core command](REPRODUCIBILITY.md#3-recompute-core-comparisons-from-authorised-data)
provides that grid. All error decompositions are descriptive, not causal
attributions or evidence of trading profitability.

## Reusable calculation interfaces

| Module | Interface and expected inputs |
| --- | --- |
| [microstructure](../src/analysis/microstructure.py) | `summarize_microstructure(canonical_quotes, time_config)` accepts validated canonical quotes from the input processor |
| [errors](../src/analysis/errors.py) | `diagnose_rows(pricing_rows, quote_rows, expected_keys)` validates the ASX P2/R0/A0 sample and evaluates Decimal error identities |
| [venues](../src/analysis/venues.py) | `summarize_venues(...)` accepts paired P2 prices, canonical observations, exact common labels and microstructure summaries |
| [contributions](../src/analysis/contributions.py) | `input_contributions(pricing_df, quotes_df)` and `fixed_fee_comparisons(quotes_df)` compare aligned model/scenario rows |
| [sensitivity](../src/analysis/sensitivity.py) | `core_diagnostics(aligned, pricing, quotes, canonical, config)` evaluates ASX baseline input/cost and update controls |
| [pipeline](../src/analysis/pipeline.py) | `run_diagnostics(data_dir=..., output_dir=...)` or `run_diagnostics(demo=True)` connects the interfaces and returns aggregates |

The module docstrings define required fields and validity conventions. Using
these lower-level interfaces requires prepared inputs; arbitrary quote arrays
are not interchangeable with the validated canonical panel.

## Historical calendar admission

[history.py](../src/analysis/history.py) separately exports `parse_number`,
`positive_close` and `build_intervals`. Prepared close records are paired on
identical start/end dates for both instruments. The helper distinguishes weekends
and source-coded common holidays from missing weekdays or one-sided closures.
It retains excluded candidate intervals and their reasons.

Calendar eligibility does not establish adjusted-price conventions, continuous
futures mapping or point-in-time availability. The helper therefore retains
`formal_use_valid=False` and `availability_verified=False`. It does not read
proprietary workbooks, fit historical beta, or reproduce the full learning
experiments. Those statistical APIs and their separate demonstration remain
described in the [reproduction guide](REPRODUCIBILITY.md#experiment-apis).
