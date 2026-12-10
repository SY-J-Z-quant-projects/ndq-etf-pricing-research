# NDQ ETF Valuation and Quote Diagnostics

A quantitative research case study of an Australian Nasdaq-100 ETF while the regular US equity market is closed. The analysis connects futures and foreign-exchange updates to ETF valuation, builds cost-based bid/ask quotes, and tests whether market-informed corrections add value beyond simple persistence.

## Main findings

| Question | Result | Interpretation |
| --- | --- | --- |
| Do futures and FX updates improve contemporaneous valuation? | ASX midpoint RMSE falls from **22.04 bps** for a static estimate to **11.89 bps** with futures and **5.22 bps** with futures plus FX. | Updating both inputs improves fit on this session. The market midpoint is a reference price, not independently observed NAV. |
| Can one close quote conceal a weak model? | The model centre is below the market while its spread is too wide. Correcting the centre improves bid RMSE but worsens ask RMSE from **1.56 to 6.11 bps** in a controlled comparison. | Centre and width errors can cancel at one endpoint. Bid and ask performance must be evaluated together. |
| Does rolling correction outperform a strong forecasting baseline? | Final-two-hour midpoint RMSE is **0.80 bps** for rolling correction versus **0.72 bps** for strict midpoint persistence. | A large improvement over structural valuation does not establish incremental predictive value. |

The valuation comparison uses 4,320 common five-second observations per venue on **9 October 2026**, 10:00–16:00 Australia/Sydney. The prediction comparison uses 1,440 common targets from 14:00–16:00 and an explicit information-availability convention. These are different tasks and samples; their RMSE figures should not be combined into a single improvement sequence.

## Research approach

- Reconstruct valid midpoints from bid/ask pairs, distinguish quote validity from trade and depth availability, and align data in UTC without interpolation or forward filling.
- Update the USD equity basket with Nasdaq futures, retain cash separately, and convert to AUD using USD-per-AUD exchange rates.
- Add creation fees, hedge half-spreads, margin and basis allowances; round bids down and asks up to the A$0.01 tick.
- Decompose quote errors into centre and full-width components; test reference prices, hedge timing, fee allocation and discretisation.
- Compare strictly historical corrections with information-matched persistence baselines. Retain negative findings from historical-beta, pressure-signal and clustering checks.

## Explore the project

| Entry point | What it contains |
| --- | --- |
| [Research note](reports/research_note.md) · [PDF](reports/NDQ_Research_Note.pdf) | A concise account of the question, methods, findings and limitations |
| [Detailed analysis](reports/full_analysis.md) | Full research discussion, figures and links to summary tables |
| [Research notebook](notebooks/NDQ_Research.ipynb) | Executable reader for the saved empirical summaries |
| [Calculation source](src/) | Quote cleaning, valuation, costs, exact tick rounding, evaluation and diagnostic models |
| [Data guide](docs/DATA.md) · [Reproduction guide](docs/REPRODUCIBILITY.md) | Input schema, information clock and the scope of each execution path |
| [Method specification](docs/METHODOLOGY.md) · [Project map](docs/PROJECT_MAP.md) | Equations and a chapter-to-code/result index |
| [Forward comparison](docs/FORECASTING.md) | Runnable midpoint and bid/ask prediction comparisons |
| [Aggregate diagnostics](docs/DIAGNOSTICS.md) | Microstructure, paired venues, opening errors, input effects and cost decompositions |

![Forecast comparison](figures/figure_11.png)

## Run a demonstration

Python 3.12 is the supported target. From the repository root:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/run_analysis.py --demo --output-dir outputs/demo
python scripts/run_forecast.py --demo --output-dir outputs/forecast-demo
python scripts/run_diagnostics.py --demo --output-dir outputs/diagnostics-demo
python -m unittest discover -s tests -v
```

The demo generates explicitly **synthetic** quotes and exercises the original data rules, pricing equations, costs and tick logic. Its results are separate from the saved empirical study. For Windows activation and authorised local data, see the [reproduction guide](docs/REPRODUCIBILITY.md).

## What is included

The public release contains calculation modules, parameter values, 74 aggregate result tables, 14 research figures, a notebook and report. The core, forward and aggregate-diagnostic commands recompute contemporaneous valuation, cost-based quotes, forward comparisons and main-study error/microstructure summaries from matching authorised CSV inputs. The detailed reader loads the published summaries. Historical and learning experiments have callable diagnostic functions, a [synthetic API example](examples/diagnostics_demo.py) and saved empirical results; their original data preparation and full empirical reruns are outside these commands. See the [project map](docs/PROJECT_MAP.md) for exact coverage.

## Data and scope

The empirical study uses supplied LSEG-format NDQ, Nasdaq futures, AUD/USD and historical reference extracts, plus basket parameters. Original market-data files and source workbooks are not distributed here; public redistribution rights have not been established. Reproducing the empirical results requires separately authorised inputs matching the documented schema. Any synthetic examples are demonstrations and do not reproduce the empirical findings.

This is a single-session market-price study. Bar-close availability at label time plus five seconds is an explicit assumption; indicative FX spreads are not verified executable costs. The later part of the session had been inspected during earlier research, so the chronological comparison is not an untouched blind test. The analysis does not establish trading profitability, true NAV accuracy or performance on subsequent days.
