# Project map

Start with the [research note](../reports/research_note.md) for the main findings, then use the [full analysis](../reports/full_analysis.md) or [reading notebook](../notebooks/NDQ_Research.ipynb) for all 14 sections. The repository contains 74 aggregate tables and 14 figures. The notebook displays these saved study outputs; running it does not rerun the original market-data analysis.

## Scientific coverage

| Section | Scientific question | Code and execution scope |
| --- | --- | --- |
| 1. Research design | How should structural value, costs and market quotes be compared? | [Common-sample evaluation](../src/integration/evaluation.py); study design and limitations in the analysis |
| 2. Data and empirical sample | Which quotes are valid, aligned and available? | [Input processing](../src/intraday/processing.py), [data contract](DATA.md); validation and exact joins run in all three calculation commands |
| 3. Basket valuation and quote construction | How do basket/reference equations and cost rules define the baseline? | [Valuation](../src/pricing/values.py), [costs and rounding](../src/spread/core.py); local core command |
| 4. Futures, FX and cash | What changes when model inputs are added in sequence? | T/P0/P1/P2 comparisons in [core pipeline](../src/pipeline.py) |
| 5. Reference and timing sensitivity | How much do reference choices and availability assumptions matter? | R0/R1/R2 and A0/A1 in the core pipeline; exact input contribution tables are also preserved |
| 6. Cost quotes and creation scale | Which cost components drive width and tick changes? | Q0/Q1 and creation-scale comparisons in the core pipeline; [cost API](../src/spread/core.py) exposes component and fixed-fee calculations |
| 7. Microstructure and cross-venue evaluation | How do spread, depth, updates and opening effects differ? | [Microstructure distributions](../src/analysis/microstructure.py), [paired venues and opening decomposition](../src/analysis/venues.py), and update-conditioned errors run through the [aggregate-diagnostic command](DIAGNOSTICS.md) |
| 8. Historical beta | Does an estimated hedge ratio improve economic errors? | [OLS/HAC and holdout statistics](../src/diagnostics/statistics.py) accept prepared arrays; [valuation sensitivity](../src/pricing/sensitivity.py) accepts a beta assumption. [Calendar-admission helpers](../src/analysis/history.py) accept prepared close records; EOD ingestion, full fitting orchestration and source-convention verification remain outside the commands |
| 9. Directional valuation | Do hedge-side direction and cost mapping explain quote errors? | [Directional engine](../src/spread/directional.py) is used in the forward command; the full saved directional interval and quote summaries remain available |
| 10. Market-implied pricing | Do strictly past market gaps beat simple persistence? | [Forward midpoint models](../src/forecasting/models.py) and [forward pipeline](../src/forecasting/pipeline.py), runnable through the forward command |
| 11. Cost allocation and quote prediction | Can centre, width and their error cancellation be separated? | [Forward quote models](../src/forecasting/quotes.py) and aggregate endpoint decomposition in the forward command |
| 12. Learning experiments | Do pressure signals or descriptive clusters add useful information? | [Pressure](../src/diagnostics/pressure.py) and [clustering](../src/diagnostics/clustering.py) functions, [synthetic examples](../examples/diagnostics_demo.py) and saved results; separate prepared-input experiments, outside the three calculation commands |
| 13. Research synthesis | Which improvements survive the right benchmark? | All main and negative findings, interpretation and limits in the analysis |
| 14. Reproducibility | What is saved, runnable and still data-dependent? | [Reproduction guide](REPRODUCIBILITY.md), [forward guide](FORECASTING.md), [diagnostic API notes](../src/diagnostics/README.md) |

## Entry points

| Entry point | What it does |
| --- | --- |
| `notebooks/NDQ_Research.ipynb` | Displays the saved 74 aggregate tables and 14 figures, from either the repository root or notebook directory |
| `python scripts/run_analysis.py --demo --output-dir outputs/core-demo` | Demonstrates core calculations on a small synthetic quote sample |
| `python scripts/run_analysis.py --data-dir /path/to/authorised-inputs --output-dir outputs/core-local` | Recomputes core valuation, cost, reference/time and common-sample comparisons from local extracts |
| `python scripts/run_forecast.py --demo --output-dir outputs/forecast-demo` | Demonstrates the connected forward workflow on a complete synthetic session |
| `python scripts/run_forecast.py --data-dir /path/to/authorised-inputs --output-dir outputs/forecast-local` | Recomputes forward midpoint/quote metrics and centre-width error decomposition from local extracts |
| `python scripts/run_diagnostics.py --demo --output-dir outputs/diagnostics-demo` | Rebuilds baseline microstructure, input/cost effects, signed-error identities and paired/opening summaries from a complete synthetic session |
| `python scripts/run_diagnostics.py --data-dir /path/to/authorised-inputs --output-dir outputs/diagnostics-local` | Recomputes those aggregate diagnostics from authorised session extracts |
| `python examples/diagnostics_demo.py` | Exercises supplementary statistical and learning APIs on synthetic observations; requires `requirements-experiments.txt` |
| `python -m unittest discover -s tests -v` | Runs public unit and integration tests using synthetic inputs |

All three calculation commands require a new or empty output directory. Their receipts distinguish synthetic and empirical inputs, and they write aggregate results. The empirical inputs must meet the fixed study configuration and [input requirements](DATA.md). Historical close parsing/calendar admission is available as a pure API; complete EOD ingestion/fitting, pressure/clustering orchestration, and the proprietary workbook reader are not a one-command part of this release. The scientific results of those analyses remain readable, and their exported calculation functions are identified above.

## Tables and figures

The [table directory](../results/tables/) preserves stable identifiers used in the analysis. IDs therefore have gaps: selected source-record examples, individual holdings and worksheet-cell records were omitted. A numbering gap is not an omitted conclusion. Published tables preserve aggregate scientific results, including failed model improvements and conditional robustness checks.

| Table IDs | Main contents |
| --- | --- |
| 1–11 | Sample counts, coverage, quality rules and quote updates |
| 19–26 | Controlled valuation, input contributions and reference/timing comparisons |
| 32–40 | Quote costs, signed endpoint errors and creation-scale sensitivities |
| 41–47 | Spread/depth distributions, session and update sensitivities |
| 48–61 | Historical sample limits, beta inference, hedge errors and economic sensitivity |
| 62–67 | Directional valuation and quote errors |
| 68–73 | Forward midpoint comparisons and mature-sample checks |
| 74–82 | Quote width/cost comparisons, rounding and endpoint-error decomposition |
| 83–89 | Pressure prediction and descriptive market-state clustering |

These ranges describe the groups; only the published IDs within each range exist. All 14 study figures are in the [figure directory](../figures/) and appear with their scientific discussion in the full analysis. The saved figures and tables provide the complete reading path without redistributing original quote records.
