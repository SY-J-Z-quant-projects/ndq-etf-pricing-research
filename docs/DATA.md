# Data and information clock

The empirical sample contains 4,320 five-second labels per venue on 9 October 2026, from 10:00 inclusive to 16:00 exclusive in Australia/Sydney (UTC+11). Processing uses timezone-aware UTC.

## Authorised local inputs

The core pipeline accepts LSEG-style CSV extracts with these filenames:

| Filename | Instrument identifiers | Role |
| --- | --- | --- |
| `ndq.csv` | `NDQ.AX`, `NDQ.CHA` | ETF quotes on ASX and Cboe |
| `nq.csv` | `NQc1`, with `Alias Underlying RIC` equal to `NQZ26` | Nasdaq futures quotes |
| `fx.csv` | `AUD=` | Indicative USD-per-AUD quotes |

All three files must contain these 13 column headers, with the spelling shown:

| Required column | Meaning and validation |
| --- | --- |
| `#RIC` | Instrument identifier from the table above |
| `Alias Underlying RIC` | Must be `NQZ26` for every `NQc1` row; may be blank for the other instruments |
| `Date-Time` | Timestamp with an explicit UTC offset or `Z` |
| `Close Bid` | Closing bid for the summary interval |
| `Close Ask` | Closing ask for the summary interval |
| `Close Mid Price` | Source midpoint; values may be blank |
| `Close Bid Size` | Displayed bid size; values may be blank |
| `Close Ask Size` | Displayed ask size; values may be blank |
| `Last` | Trade price; values may be blank |
| `Volume` | Trade volume; values may be blank |
| `No. Trades` | Trade-event count; values may be blank |
| `No. Bids` | Bid-event count; values may be blank |
| `No. Asks` | Ask-event count; values may be blank |

`GMT Offset` is optional. When supplied, it is retained as source metadata; timestamp conversion uses the explicit offset in `Date-Time` and does not apply `GMT Offset` a second time. UTF-8 CSVs with or without a byte-order mark are accepted. Duplicate headers, malformed rows, unexpected instrument identifiers and a mismatched NQ alias are rejected by the [input parser](../src/intraday/processing.py).

Instrument price units are AUD per ETF unit, index points and USD per AUD respectively. Use the same full-date coverage as the research extracts, including the prior-day reference observations for R1 and R2. These observations are specified in [the parameter file](../config/research_parameters.json).

The `Close Mid Price` column must exist, but a populated source midpoint is not required: the midpoint is reconstructed from valid bid/ask pairs. Quotes must be finite, positive, non-crossed, uniquely keyed and timestamped. Locked quotes remain valid. Duplicate-key members are quarantined. Missing trade values or sizes do not by themselves invalidate quotes; missing depth is not replaced by zero. Required headers and row-level quote validity are separate checks.

## Availability assumptions

A0 assumes Close data become available five seconds after each bar's label. The label is treated as the bar start; this is an explicit assumption, not verified vendor metadata. A1 uses one earlier hedge bar. Exact joins are used without interpolation, forward fill or as-of matching. The last selected label, 15:59:55, is assumed available at 16:00.

The forecasting functions separately distinguish strict prior market history from information at the decision boundary. Same-label valuation and forward forecasting therefore have different information sets.

## Distribution and interpretation

The original full market-data extracts, constituent-level holdings and source workbooks are not included because public redistribution rights have not been established. The repository contains aggregate study tables, research figures and a small number of selected dated quote examples used to explain the findings. Some charts display the studied intraday price paths. Published material therefore includes both aggregates and selected observations; it is not a replacement market-data feed.

Basket quantities, reference prices, cash/accruals, creation units and cost assumptions originated in an input valuation workbook. Its portfolio composition file contained 101 securities, with stock valuation date 8 October 2026 and effective date 9 October 2026. Only aggregate basket values and the parameters needed by the models are published in the parameter file; constituent rows and worksheet-cell exports are excluded. The original study reconciled Python and Decimal calculations against saved workbook values and extracted formulas. This was a formula-and-cache reconciliation, not a native Excel recalculation. The separate calculation example in Section 3 is not the session's 10:00 quote.

Basket/reference and cost parameters describe this research scenario; they are not estimates of current ETF holdings or live dealer costs. The [methodology](METHODOLOGY.md) defines their units and use.

Historical QQQ/futures data are also not distributed. Adjustment, continuous-contract mapping and exact close availability remain limitations of that diagnostic. The primary model retains unit beta.

Sources for field semantics: [quote persistence and event counts](https://community.developers.lseg.com/discussion/95336/avoiding-empty-rows-during-rth-extraction), [UTC and GMT-offset fields](https://community.developers.lseg.com/discussion/133234/what-to-do-with-the-gmt-offset-value-in-the-tickhistoryrequest-in-tick-history), and [indicative FX quotes](https://developers.lseg.com/en/article-catalog/article/Comparative-analysis-of-LSEG-FX-tick-datafeeds-during-periods-of-high-market-volatility).
