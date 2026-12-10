# Reproduction guide

The saved study, synthetic demonstrations and local empirical recomputation are labelled separately. Core valuation, baseline aggregate diagnostics and forward prediction have distinct commands. The diagnostic command uses the contemporaneous A0 clock; prediction uses its separately specified decision clock.

## 1. Read the saved study

The [detailed analysis](../reports/full_analysis.md), [research note](../reports/research_note.md) and [PDF](../reports/NDQ_Research_Note.pdf) can be read without Python. The notebook reads 74 published aggregate CSV tables and 14 figures from this repository. It does not fit the original models when opened or executed.

For an interactive notebook, use Python 3.12 and install `requirements-dev.txt` in a virtual environment, then select that environment in your notebook editor. Open `notebooks/NDQ_Research.ipynb`, with the working directory either the repository root or `notebooks/`, and run all cells. A reader run verifies access to saved outputs; it is not a new independent empirical test.

## 2. Run the synthetic demonstration

From the repository root:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/run_analysis.py --demo --output-dir outputs/demo
python -m unittest discover -s tests -v
```

On Windows PowerShell, create the environment with `py -3.12 -m venv .venv` and activate using `.venv\Scripts\Activate.ps1`. The Windows instructions have not been separately tested.

The demo deterministically generates a small set of synthetic quotes, applies the same validation and alignment functions, and calculates the reference/time/cost scenarios. It marks the receipt `synthetic: true`. Its prices and metrics do not reproduce or validate the empirical study. Output folders must be new or empty; the command refuses to write into a nonempty directory.

## 3. Recompute core comparisons from authorised data

```sh
python scripts/run_analysis.py --data-dir /path/to/authorised-inputs --output-dir outputs/local
```

Supply `ndq.csv`, `nq.csv` and `fx.csv` as described in the [data guide](DATA.md). The CLI validates the R1/R2 reference observations and the study information clock. It recomputes T/P0/P1/P2, Q0/Q1, exact outward tick rounding, the three reference scenarios, two timing scenarios, creation-scale sensitivities and common-sample error metrics. It writes aggregate outputs and a receipt, not a public copy of the underlying quote panel.

The fixed [parameter file](../config/research_parameters.json) describes the studied session and parameter values. The [methodology](METHODOLOGY.md) specifies the formulas, units, evaluation denominators and timing assumptions implemented by the core modules. A different date or instrument universe requires an explicit new research design; merely renaming unrelated CSVs will not reproduce these results.

The separate [forward-calculation guide](FORECASTING.md) documents the command for rebuilding the forecasting comparisons from authorised inputs. Running the core command above does not run that separate workflow.

## 4. Run forward comparisons

```sh
python scripts/run_forecast.py --demo --output-dir outputs/forecast-demo
python scripts/run_forecast.py --data-dir /path/to/authorised-inputs --output-dir outputs/forecast-local
```

The first command builds a complete synthetic session; the second uses authorised input files. Both connect the validated panel, strict-history predictors, quote models and aggregate evaluation. The output includes midpoint metrics, bid/ask/centre/width metrics, an endpoint-error decomposition and a source-hash receipt. No per-label input or forecast panel is written. See the [forward guide](FORECASTING.md) for exact sample and timing rules.

## 5. Recompute aggregate diagnostics

```sh
python scripts/run_diagnostics.py --demo --output-dir outputs/diagnostics-demo
python scripts/run_diagnostics.py --data-dir /path/to/authorised-inputs --output-dir outputs/diagnostics-local
```

This command requires a complete 4,320-label session for each venue and computes the R0/A0 baseline. It connects microstructure distributions, input ablations, cost sensitivities, signed quote-error identities, paired-venue errors and opening concentration. It writes aggregate CSV tables and JSON receipts while retaining individual quotes and model observations only in memory. The [diagnostic guide](DIAGNOSTICS.md) maps outputs to the saved study and distinguishes baseline coverage from the full reference/time scenario grid.

## Experiment APIs

| Module | Scope |
| --- | --- |
| `src.forecasting.models` | Strictly historical gap corrections and persistence benchmarks |
| `src.forecasting.quotes` | Forward quote and cost-allocation scenarios |
| `src.spread.directional` | Correct hedge-side mapping and endpoint rounding |
| `src.pricing.sensitivity` | Conditional beta centre changes with fixed cost rates |
| `src.analysis.history` | Prepared-close parsing and matched-interval calendar admission; formal use remains unverified |
| `src.analysis` | Baseline input/cost contributions, quote errors, microstructure distributions and paired-venue summaries |
| `src.diagnostics.statistics` | OLS, HAC covariance, Student-t inference and hedge-error summaries |
| `src.diagnostics.pressure` | Timestamped pressure-signal samples and autoregressive comparisons |
| `src.diagnostics.clustering` | Quote-state features, training-only scaling, clustering and agreement summaries |

Install `requirements-experiments.txt` for clustering. See the [diagnostic API notes](../src/diagnostics/README.md). The historical and learning modules provide calculation APIs; historical calendar admission is exported, while EOD ingestion and full empirical fitting still require separately prepared authorised data. The core CLI does not run these experiments. Their empirical results are provided in the saved analysis. Workbook decoding is outside the public calculation interfaces.

```sh
python -m pip install -r requirements-experiments.txt
python examples/diagnostics_demo.py
```

This example constructs synthetic returns and quote frames, exercises the three diagnostic modules and checks ten numerical or timing properties. It does not reproduce the empirical historical or learning estimates.

## Rebuild the reading artifacts

```sh
python -m pip install -r requirements-dev.txt
python scripts/build_reader.py
python -m pip install -r requirements-presentation.txt
python scripts/build_report.py
```

The reader builder consumes `reports/full_analysis.md`, all 74 table files and all 14 PNG files, then executes 89 code cells in the invoking Python environment. The PDF builder consumes `reports/research_note.md` and preserves clickable source references. These commands replace the respective notebook/PDF after successful construction; they do not recalculate empirical data or regenerate the underlying figures.

## Verification of this release

- 109 tests passed: the complete 103-test suite plus six additional historical calendar-admission checks. Coverage includes pricing, Decimal ticks, beta identities, common samples, alignment, strict forecast availability, aggregate-error identities, paired venues and the connected public CLI/API.
- The public core pipeline was run locally against 103,680 original input records, producing 17,280 aligned panel rows across the venue/time-scenario combinations.
- 192 pricing-metric rows and 3,456 quote-metric rows were compared with the accepted research outputs. All fields matched with zero relative tolerance and `5e-12` absolute numeric tolerance; the largest difference was `2.22e-12`. Sample-audit numeric values matched exactly. These are numerical comparisons, not byte identity claims.
- The forward command was replayed from authorised inputs over 4,320 paired session labels, with 1,440 final-two-hour targets per venue. Across published tables 68, 72, 74 and 80, 180 numeric fields matched within `5e-12` absolute tolerance; the largest difference was `1.78e-15`.
- An independent synthetic perturbation changed ETF targets and hedge inputs from a chosen decision boundary onwards. All 12,493 predictions and 19,220 quotes through that decision remained unchanged; the next hedge-availability boundary responded as expected.
- The reader executed all 89 code cells without errors. Its 74 table previews were checked against the CSV strings, and all 14 embedded PNGs matched the figure files. The three-page PDF was inspected page by page and its source links were checked.
- The reading edition contains 74 full-precision aggregate tables and 14 research figures. Presentation labels have been edited for the public edition; figure bytes should not be treated as unchanged source artifacts. Selected dated quote examples and intraday plots remain in the analysis. The original full quote extracts, constituent-level holdings and worksheet-cell exports are excluded, as described in the [data guide](DATA.md).
- The aggregate-diagnostic command was run on authorised extracts. An independent comparison with 14 published tables checked 1,273 fields with absolute tolerance `1e-9` and relative tolerance `1e-12`; the largest numeric difference was `1.46e-11`, in a displayed-depth statistic. The comparisons for tables 20–22, 33–35 and 47 matched exactly. A separate comparison with original production summaries checked 8,496 cells with no numeric differences. All 21 output CSVs contain aggregates, not the individual quote panel.
- Diagnostic export checks also cover source-function consistency and synthetic inference/learning examples. The historical calendar-admission rules have separate tests; the real-data historical and learning models were not refitted for this release.

Verification used macOS arm64 and Python 3.12.16. The core, notebook-development and experiment dependencies were installed successfully from public PyPI in a new environment. Dependency files record package versions. Other operating systems have not been tested for this release. The earlier study used Python 3.12.14. Computational agreement does not resolve source timing, NAV identification, executable cost or single-day generalisation limits.
