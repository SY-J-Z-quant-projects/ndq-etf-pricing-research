<a id="contents"></a>
# NDQ ETF Pricing, Quoting and Market Microstructure

This analysis presents the saved research findings, aggregate comparison tables and figures for 9 October 2026. It separates indicative valuation, cost-based quoting and forward prediction of market quotes. The companion notebook loads the published aggregate CSV files and figure files; it does not reconstruct the underlying market-data sample. The code and data requirements for the separate calculations are described in the [reproduction guide](../docs/REPRODUCIBILITY.md).

The findings cover one trading day under stated timestamp and data-definition assumptions. Agreement with market midpoints does not identify true NAV, executable hedge costs or trading profit.

## Contents
1. [Research Design: Value, Costs and Market Quotes](#section-1)
2. [Data, Validation and the Empirical Sample](#section-2)
3. [Basket Valuation and Cost-Based Quotes](#section-3)
4. [Controlled Pricing: Futures, FX and Cash](#section-4)
5. [Reference Prices and Timing Sensitivity](#section-5)
6. [Cost-Based Quoting and Creation Scale](#section-6)
7. [Market Microstructure and Cross-Venue Evaluation](#section-7)
8. [Historical Beta: Estimation and Economic Sensitivity](#section-8)
9. [Directional Valuation and Two-Sided Cost Mapping](#section-9)
10. [Market-Implied Pricing: Do Past Level Differences Help?](#section-10)
11. [Cost Allocation and Market-Quote Prediction](#section-11)
12. [Learning Experiments and Model Complexity](#section-12)
13. [Research Synthesis and Economic Interpretation](#section-13)
14. [Reproducibility and Source Access](#section-14)


<a id="section-1"></a>

<a id="chapter-1"></a>
## 1. Research Design: Value, Costs and Market Quotes

### Research question

How well can a futures-and-FX basket valuation and a cost-based quoting model explain NDQ's observed prices and spreads? The study establishes a common basket valuation and cost benchmark, then changes individual inputs and assumptions to explain improvements and remaining discrepancies.

Three different questions guide the comparisons. **Independent indicative value** uses the basket, futures and FX without calibrating to NDQ's own quotes. **Cost-based quoting** places assumed charges and hedge spreads around that value. **Market-quote prediction** uses previously observed NDQ prices or spreads to forecast subsequent quotes. Better performance in one task does not establish better performance in the others.

### Model map

| Family | What it estimates | Purpose |
|:---|:---|:---|
| T; P0, P1, P2 | Independent indicative value | Whole-NAV scaling and controlled futures, FX and cash comparisons |
| Q0, Q1 | Cost-based bid and ask | Fixed versus supplied hedge-spread inputs |
| Historical beta | Daily proxy sensitivity | Conditional regression, holdout comparison and intraday sensitivity |
| P-D, Q-D | Directional values and quote sides | Map the appropriate futures and FX sides without double-counting spreads |
| P-M | Future market midpoint | Use strictly past market–model differences and compare with price persistence |
| Q-E; Q-M | Cost scenarios; future market width | Separate fee allocation from forecasts using past quoted spreads |
| NQ pressure; K-means | Next futures change; descriptive groups | Test one extra predictor and describe intraday quote states |

P2 is the main independent-value specification; Whole-NAV scaling (T) is the comparison that applies the futures return to both stocks and cash. Q0 is a transparent cost benchmark, while Q1 and Q-E examine alternative cost assumptions. The prediction and learning experiments address separate research questions, rather than forming one overall model ranking.

### Comparison design and error measures

ASX is the primary venue; Cboe Australia provides another market observation of the same ETF. Both receive the same independent valuation. The sample contains 4,320 paired five-second labels from 10:00 to before 16:00 Sydney time on 9 October 2026. The opening, middle and closing segments are 10:00–10:30, 10:30–15:30 and 15:30–16:00. Unusually wide quotes remain in the sample when they pass the validity checks.

For model value Vₜ and venue midpoint Mₜ, signed error is measured in AUD per ETF unit or basis points:

$$e_t=V_t-M_t,\qquad e_t^{\mathrm{bps}}=10^4\frac{V_t-M_t}{M_t}.$$

For either consistently chosen unit,

$$\operatorname{Bias}=\frac1N\sum_t e_t,\qquad \operatorname{MAE}=\frac1N\sum_t |e_t|,\qquad \operatorname{RMSE}=\sqrt{\frac1N\sum_t e_t^2}.$$

Bias describes the average signed difference; MAE describes average absolute error; RMSE gives greater weight to large errors. Demeaned error measures variation around the average difference, rather than total pricing accuracy. A negative bias means the model is below the observed quote benchmark; it does not identify which price differs from fundamental value.

Each valid five-second label has equal weight. These are time-average comparisons, not volume-weighted results or 4,320 independent experiments. Quote centre, full width, bid and ask are evaluated separately, before and after tick rounding. Same-label valuation and forward prediction use different information clocks and are compared within their respective tasks.


[Back to contents](#contents)


<a id="section-2"></a>

## 2. Data, Validation and the Empirical Sample

### Which information is available?

The source inputs contain three five-second quote datasets, daily US ETF and futures history, and a portfolio composition file (PCF). NDQ quotes supply the market benchmark; futures and FX supply independent valuation inputs; the PCF specifies the creation basket; daily history supports a separate proxy-sensitivity analysis. The [data guide](../docs/DATA.md) records input provenance and the scope of public distribution.

| Source | Main fields and units | Role |
|:---|:---|:---|
| NDQ.AX and NDQ.CHA | Close bid/ask in AUD per unit, displayed sizes, trade fields; explicit Sydney UTC+11 timestamps | ASX and Cboe quotes for the same ETF, evaluated separately |
| NQc1, intraday alias NQZ26 | Close bid/ask in index points and displayed sizes; explicit UTC timestamps | Stock-basket proxy return and futures-spread input |
| AUD= | Close bid/ask in USD per AUD; explicit UTC timestamps | Currency conversion and an indicative FX-spread input |
| QQQ.O and NQc1 daily history | Trade Date and Universal Close Price | Conditional daily returns, regression and chronological holdout |
| Basket and cost reference inputs | Security quantities, reference prices, cash/accrual adjustment, creation units and fees | Aggregate basket valuation and cost assumptions |

The intraday futures alias does not establish the contract mapping throughout the daily history. A trade-date label also does not verify when a daily closing price became available. These distinctions matter for the historical beta interpretation.

### Quote validity, trade coverage and new updates

A missing trade field is not a missing quote. Finite, positive bid and ask prices with bid no greater than ask, a parseable timestamp and a unique instrument–timestamp key define a valid quote. Locked quotes are flagged and kept; crossed quotes are flagged rather than repaired by swapping sides. All rows sharing a duplicate key would be quarantined. The counts below distinguish these checks from problems actually observed.

The midpoint is reconstructed from each valid pair,

$$M_t=\frac{B_t+A_t}{2},$$

rather than requiring a populated source midpoint. This is particularly important for Cboe, whose supplied midpoint field is missing throughout the research window. Unusually wide valid quotes are included because deleting them after observing large errors would change the evaluation question.

Displayed depth has its own validity rule: finite nonnegative quantities and a positive sum are required for imbalance. Missing sizes are not replaced with zero. The FX file has usable prices but no usable depth or trade fields. No. Bids and No. Asks count quote events; they are not share quantities.

The analysis performs no additional forward filling. This does not prove that every supplied bar contains a new quote. LSEG's summary convention can carry an existing quote into a bar with zero new bid or ask events. An unchanged price can also accompany new events: ASX has 36 unchanged bid/ask pairs from 14:26:00 to 14:28:55, while the supplied fields record 83 quote events and 12 trades. The update-count diagnostics distinguish available quote states from new side updates without automatically removing either. Counts of bars since an update are not precise trade-by-trade quote ages. See the [LSEG summary-field explanation](https://community.developers.lseg.com/discussion/95336/avoiding-empty-rows-during-rth-extraction).

### Time alignment and sample definition

Explicit timestamp offsets determine conversion to UTC; results are displayed in Australia/Sydney. NQ's Date-Time ends in Z, while GMT Offset is −5. The timestamp and the separate venue-local offset can coexist: no second five-hour adjustment is applied. This follows the [LSEG field definition](https://community.developers.lseg.com/discussion/133234/what-to-do-with-the-gmt-offset-value-in-the-tickhistoryrequest-in-tick-history).

Under A0, a label is treated as the start of a five-second interval and Close information is assumed available five seconds later. Market and hedge bars are matched exactly at those assumed availability times. A1 uses the preceding hedge bar for the same market comparison. No interpolation, nearest matching or as-of join is used. The convention prevents later bars entering earlier comparisons, but does not verify this extract's bar configuration, delivery latency or simultaneous executability.

The research window has 360 opening, 3,600 middle and 360 closing labels. Its last label, 15:59:55, is assumed available at 16:00. Both venues share the 4,320 labels; models within each controlled comparison use identical valid keys. The tables separate whole-file quality counts from the research window, overlapping flags from sample losses, and quote coverage from depth and trade coverage.

The historical −9,999,402 placeholder is treated as missing, not as a negative price. Historical returns use matching intervals and calendar checks, with the US target-date close excluded from the Australian session's information set.

Finally, LSEG describes AUD= as an indicative FX Super RIC. Its prices can support the supplied-data valuation and cost scenarios, but its spread is not a verified dealer execution cost. The economic implications are examined in Section 6.


[Back to contents](#contents)


### Table 1. Raw and session row counts

| RIC | Raw rows | Session rows | Valid quotes | Missing source midpoints recovered |
| --- | --- | --- | --- | --- |
| AUD= | 34560 | 4320 | 4320 | 605 |
| ASX | 17280 | 4320 | 4320 | 496 |
| Cboe | 17280 | 4320 | 4320 | 4320 |
| NQc1 | 34560 | 4320 | 4320 | 2 |

[Complete table: 4 rows](../results/tables/t001_raw_and_session_row_counts.csv)


### Table 2. Matched sample groups

| Venue | Time convention | rows | Market quote valid | Futures quote valid | FX quote valid | Joint quote valid | Decisions at session end |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | A0 | 4320 | 4320 | 4320 | 4320 | 4320 | 1 |
| ASX | A1 | 4320 | 4320 | 4320 | 4320 | 4320 | 1 |
| Cboe | A0 | 4320 | 4320 | 4320 | 4320 | 4320 | 1 |
| Cboe | A1 | 4320 | 4320 | 4320 | 4320 | 4320 | 1 |

[Complete table: 4 rows](../results/tables/t002_matched_sample_groups.csv)


### Table 3. Computed row and validity checks

| Dataset | Computed rows | Invalid rows | Validation |
| --- | --- | --- | --- |
| Indicative valuations | 207360 | 0 | Passed |
| Bid–ask quote pairs | 466560 | 0 | Passed |

[Complete table: 2 rows](../results/tables/t003_computed_row_and_validity_checks.csv)


### Table 4. Supplied market-data coverage (intraday timestamps in UTC)

| Source | Records | Instrument(s) | Coverage start | Coverage end |
| --- | --- | --- | --- | --- |
| AU ETF NDQ 20261009 Intraday 5 Sec.csv | 34560 | NDQ.AX, NDQ.CHA | 2026-10-08T13:00:00Z | 2026-10-09T12:59:55Z |
| US FUT NQ 20261008-09 Intraday 5 Sec.csv | 34560 | NQc1 | 2026-10-08T00:00:00Z | 2026-10-09T23:59:55Z |
| FX AUD USD 20261008-09 Intraday 5 Sec UTC.csv | 34560 | AUD= | 2026-10-08T00:00:00Z | 2026-10-09T23:59:55Z |
| US ETF Nasdaq 100 20261009 EOD 1yr.csv | 1827 | 7 daily RICs | 2025-10-10 (trade date only) | 2026-10-09 (trade date only) |

[Complete table: 4 rows](../results/tables/t004_supplied_market_data_coverage_intraday_timestamps_in_utc.csv)


### Table 5. Quote, midpoint, depth and trade-field coverage in the research window

| Instrument | Raw rows | Session rows | Valid quotes | Missing source midpoints recovered | Depth available | Bars with trade fields |
| --- | --- | --- | --- | --- | --- | --- |
| AUD/USD | 34560 | 4320 | 4320 | 605 | 0 | 0 |
| ASX NDQ | 17280 | 4320 | 4320 | 496 | 4320 | 1664 |
| Cboe NDQ | 17280 | 4320 | 4320 | 4320 | 4320 | 454 |
| NQ futures | 34560 | 4320 | 4320 | 2 | 4320 | 3894 |

[Complete table: 4 rows](../results/tables/t005_quote_midpoint_depth_and_trade_field_coverage_in_the_research_window.csv)


### Table 6. Data conditions and timezone metadata (overlapping counts; not additive exclusions)

| Check | All supplied intraday rows | Research-window rows |
| --- | --- | --- |
| Missing bid or ask | 0 | 0 |
| Non-numeric bid or ask | 0 | 0 |
| Price placeholder | 0 | 0 |
| Unparseable timestamp | 0 | 0 |
| Non-finite bid or ask | 0 | 0 |
| Non-positive bid or ask | 0 | 0 |
| Crossed quote | 2249 | 0 |
| Locked quote | 185 | 0 |

[Complete table: 11 rows](../results/tables/t006_data_conditions_and_timezone_metadata_overlapping_counts_not_additive_exclusions.csv)


### Table 7. Mutually exclusive sample flow

| Instrument | Raw rows | Unparseable-time losses | Duplicate-key losses | Outside-session rows | Invalid session quotes | Retained session quotes |
| --- | --- | --- | --- | --- | --- | --- |
| AUD/USD | 34560 | 0 | 0 | 30240 | 0 | 4320 |
| ASX NDQ | 17280 | 0 | 0 | 12960 | 0 | 4320 |
| Cboe NDQ | 17280 | 0 | 0 | 12960 | 0 | 4320 |
| NQ futures | 34560 | 0 | 0 | 30240 | 0 | 4320 |

[Complete table: 4 rows](../results/tables/t007_mutually_exclusive_sample_flow.csv)


### Table 8. Data quality and cleaning decisions

| Issue | Why it matters | Rule | Observed effect | Result or remaining limitation |
| --- | --- | --- | --- | --- |
| Venue identity | Both venues quote the same underlying asset. | Retain the RIC and pair by timestamp; do not pool as independent observations. | 4,320 ASX and 4,320 Cboe session rows | Shared valuation, separate market evaluation. |
| Missing source midpoint | Deleting a row would discard valid bid/ask information. | Recompute midpoint from valid bid and ask only. | AUD/USD: 605; ASX NDQ: 496; Cboe NDQ: 4,320; NQ futures: 2 | No interpolation or price imputation is required. |
| Blank trade or size fields | A quote need not coincide with a reported trade; quantity coverage has another purpose. | Separate quote, depth and trade-field validity; preserve missing values. | See the field-coverage table above. | Coverage does not measure executions or private inventory. |
| UTC timestamp and venue timezone metadata | A second timezone shift would misalign hedges and NDQ. | Use the explicit UTC timestamp; retain the separate venue offset as metadata. | NQ futures: 4,320 | True bar endpoints and latency remain unverified. |
| Crossed or locked quotes | A crossed book cannot provide the intended valid mid/spread benchmark. | Exclude crossed quotes from quote validity; retain and flag locked quotes. | Crossed outside/session: ASX NDQ: 2,249 / None observed | Crossed observations occur outside the research session; no session loss. |
| Duplicate keys and missing labels | Ambiguous or missing matches could change the comparison sample. | Quarantine all duplicate-key members; require exact joins and no filling. | Duplicates: None observed; missing canonical session labels: 0 | No duplicate or grid-gap losses occur in the observed session. |
| Historical numeric placeholder | A sentinel is neither a valid price nor a return. | Recognize the supplied sentinel; apply the separate historical interval rules. | 69 rows; 207 cells across close, VWAP and volume | Counts do not establish corporate-action or contract-roll adjustment. |
| Very wide valid Cboe quotes | Deleting influential quotes would condition the benchmark on the result. | Apply no wide-spread exclusion; retain all valid session quotes. | 4,320 valid Cboe session quotes retained | Opening influence is analysed separately without changing the primary sample. |

[Complete table: 9 rows](../results/tables/t008_data_quality_and_cleaning_decisions.csv)


### Table 9. Exact-time market–futures–FX matching

| Venue | Time convention | Market labels | Valid matched triples | Final labels available at 16:00 |
| --- | --- | --- | --- | --- |
| ASX | A0 | 4320 | 4320 | 1 |
| ASX | A1 | 4320 | 4320 | 1 |
| Cboe | A0 | 4320 | 4320 | 1 |
| Cboe | A1 | 4320 | 4320 | 1 |

[Complete table: 4 rows](../results/tables/t009_exact_time_market_futures_fx_matching.csv)


### Table 10. Predefined session partition

| Sydney label window | ASX | Cboe |
| --- | --- | --- |
| 10:00–10:30 (opening) | 360 | 360 |
| 10:30–15:30 (middle) | 3600 | 3600 |
| 15:30–16:00 (closing) | 360 | 360 |

[Complete table: 3 rows](../results/tables/t010_predefined_session_partition.csv)


### Table 11. Quote availability and update events: 10:00–16:00 Sydney, 4,320 five-second intervals per series

| Series | N | Zero bid events | Zero ask events | Zero on both sides | Any positive quote event | Positive trade-count intervals |
| --- | --- | --- | --- | --- | --- | --- |
| ASX | 4320 | 1746 | 944 | 496 | 3824 | 1664 |
| Cboe | 4320 | 1046 | 934 | 361 | 3959 | 454 |
| NQ | 4320 | 7 | 8 | 2 | 4318 | 3894 |
| AUD/USD | 4320 | 605 | 605 | 605 | 3715 | 0 |

[Complete table: 4 rows](../results/tables/t011_quote_availability_and_update_events_10_00_16_00_sydney_4_320_five_second_intervals_per_series.csv)


<a id="section-3"></a>

## 3. Basket Valuation and Cost-Based Quotes

### Common economic specification

The comparisons use a common basket, reference prices, creation-unit divisor, cost direction and tick rule. Holding these inputs fixed makes the effects of futures, FX, cash treatment and fee allocation separately interpretable. The [methodology](../docs/METHODOLOGY.md) links the specifications to the calculation modules and parameter file.

### Basket value and currency conversion

The PCF supplies the quantities and USD reference prices for 101 securities. Their aggregate stock value is

$$S_0=\sum_{i=1}^{101}q_i p_{i,0}.$$

The basket includes a cash/accrual adjustment C₀, kept separate from the stock exposure. For D ETF units per creation basket and X₀ USD per AUD,

$$K_E=\frac{S_0+C_0}{X_0},\qquad NAV_0=\frac{S_0+C_0}{D X_0}.$$

Dividing USD by USD per AUD produces AUD; dividing by D then gives AUD per ETF unit. D is the basket's 200,000 units, not total fund units outstanding. The basket has stock valuation date 8 October 2026 and effective date 9 October 2026.

### Updating the reference value

NQ futures proxy the US stock basket during Australian trading, outside the regular US cash session. Whole-NAV scaling (T) applies the futures price ratio to the entire reference basket value and then converts at the current exchange rate:

$$T_t=\frac{(S_0+C_0)(F_t/F_0)}{D X_t}.$$

F₀ and Fₜ are reference and current futures prices in index points; X₀ and Xₜ are USD-per-AUD rates. A higher Xₜ means one AUD buys more USD, reducing the AUD value of a fixed USD asset amount. This explains the denominator. The formula assumes one-for-one basket sensitivity to futures and also applies the futures return to the accrual adjustment; Section 4 isolates these treatments.

### From value to bid and ask

The Q0 benchmark allocates six components to a one-sided cost rate: fixed creation fees, variable creation fees, futures and FX hedge half-spreads, margin, and a basis/EFP allowance. EFP means **Exchange for Physical**, an exchange of futures and physical exposure; here it motivates an assumed basis allowance, not an observed execution charge. Denote the fixed AUD fee by c(fixed), variable fee rate by c(variable), full hedge spreads by s(futures) and s(FX), one-sided margin by m, and half the full basis allowance by e. For one creation basket, with fixed cost references F(E) and X(E),

$$h_E=\frac{c_f}{K_E}+c_v+ \frac{1}{2}\left(\frac{s_F}{F_E}+\frac{s_X}{X_E}\right)+m+e.$$

The fixed fee is divided by basket AUD value before being added to rates. Full hedge spreads and the full basis allowance are halved; the already one-sided margin is not. One basis point is 10⁻⁴ as a rate. The raw quote and its AUD 0.01 outward rounding rule are

$$B_t=T_t(1-h_E),\qquad A_t=T_t(1+h_E).$$

$$B_t^{\mathrm{tick}}=\delta\left\lfloor\frac{B_t}{\delta}\right\rfloor, \qquad A_t^{\mathrm{tick}}=\delta\left\lceil\frac{A_t}{\delta}\right\rceil, \qquad \delta=0.01\ \mathrm{AUD}.$$

Outward rounding widens the quote by less than two ticks and can move its centre by up to half a tick. Rounded endpoints have two decimals, but their centre may require three. The implementation uses exact Decimal tick arithmetic.

### Numerical reference and interpretation

The reference calculation checks units, cost allocation and endpoint rounding before the empirical comparisons. Its source-input reconciliation is described in the [data guide](../docs/DATA.md).

Initial NAV is approximately AUD 64.143846 per unit. The separate worked snapshot changes futures from 30,969.5 to 31,266 and FX from 0.69625 to 0.695, giving iNAV of AUD 64.874427 and one-sided cost of 5.2435 bps. The rounded bid/ask is AUD 64.84/64.91. This snapshot checks the calculation; it is not the study's 10:00 observation.

Empirical evaluation measures the full spread relative to the market midpoint. This denominator differs from ask/bid minus one and from a cost rate relative to model value. The comparisons below retain the same market denominator across models.


[Back to contents](#contents)


<a id="section-4"></a>

<a id="chapter-4"></a>
## 4. Controlled Pricing: Futures, FX and Cash

### Which inputs explain the improvement?

Let S₀ be the reference USD stock basket, C₀ the cash/accrual adjustment, D the basket's ETF units, Fₜ the futures price in points, and Xₜ USD per AUD. The static control is

$$P0_t=\frac{S_0+C_0}{D X_0}.$$

It measures valuation error when the reference value is left unchanged. P1 updates stocks with futures while keeping reference FX:

$$P1_t=\frac{S_0(F_t/F_0)+C_0}{D X_0}.$$

P1 already separates cash from the stock return. P2 adds current FX:

$$P2_t=\frac{S_0(F_t/F_0)+C_0}{D X_t}.$$

Thus P1 to P2 isolates the FX update in this sequence. Comparing T with P2 instead isolates whether cash follows futures:

$$T_t-P2_t=\frac{C_0}{D X_t}\left(\frac{F_t}{F_0}-1\right).$$

Cash is only USD 235 against about USD 8.93 million of stocks, so a very small difference is expected.

### Results on the same ASX sample

| Model | Bias (bps) | MAE (bps) | RMSE (bps) |
|:---|---:|---:|---:|
| P0 | −19.450 | 19.846 | 22.042 |
| P1 | 5.928 | 11.128 | 11.887 |
| Whole-NAV scaling (T) | −5.153 | 5.153 | 5.218 |
| P2 | −5.154 | 5.154 | 5.219 |

Futures substantially improve on P0, and adding FX reduces error further. Cash separation has negligible practical effect; T is marginally closer to the observed midpoint. P2's role follows its treatment of the basket, rather than a claim that it outperforms T on this day.

### Level error, intraday variation and economic scale

The population-variance decomposition is

$$\operatorname{MSE}=\operatorname{Bias}^2+ \frac1N\sum_t(e_t-\overline e)^2.$$

P2 averages **3.31 cents below the ASX midpoint**, about 3.31 one-cent ticks, against a mean full market spread of 1.73 cents. It is below the observed bid in 4,319 of 4,320 intervals. The average level difference is therefore about 1.92 times the average market spread: small relative to the ETF price, but material for quoting.

About 97.51% of P2's remaining ASX MSE is squared bias, while demeaned error RMSE is only 0.824 bps. Restricting the diagnostic to 3,714 labels where NQ and FX each record at least one side update gives RMSE of 5.238 bps, close to 5.219 for the full sample. The level difference is not confined to bars without recorded hedge updates; this conditional subset does not replace the main sample.

The additional two-by-two input comparison includes an FX-only control as well as P0, P1 and P2. Futures alone mainly change the mean level difference; the joint update also sharply reduces variation in the error. FX alone performs poorly in this sample. Consequently, the improvements along P0 → P1 → P2 depend on the order of additions and are not separate, additive causal contributions.

Demeaning uses the complete evaluation sample and is a diagnostic of the error distribution, not an investable correction. The persistent level difference cannot be assigned uniquely to reference prices, the futures proxy or the market price, and does not establish a true NAV error or executable arbitrage.


[Back to contents](#contents)


### Table 19. Full-day valuation errors by model

| Venue | Pricing model | N | Bias (AUD/unit) | Bias (bps) | MAE (bps) | RMSE (bps) |
| --- | --- | --- | --- | --- | --- | --- |
| ASX | T | 4320 | -0.0331180582683804 | -5.153010380597111 | 5.153010380597111 | 5.218399749183643 |
| ASX | P0 | 4320 | -0.125069114591768 | -19.449508680069684 | 19.84558255513212 | 22.041743698017672 |
| ASX | P1 | 4320 | 0.0381110387505202 | 5.927850437245433 | 11.1279157192752 | 11.88680875740874 |
| ASX | P2 | 4320 | -0.0331223447135294 | -5.153676997642802 | 5.153676997642802 | 5.219061227251339 |
| Cboe | T | 4320 | -0.0338356508609728 | -5.260177990387032 | 5.260177990387032 | 8.27174570664688 |
| Cboe | P0 | 4320 | -0.1257867071843604 | -19.556169703752115 | 19.968495084962285 | 23.17146045030327 |
| Cboe | P1 | 4320 | 0.0373934461579278 | 5.821032727634247 | 11.447199919437994 | 13.763546717301375 |
| Cboe | P2 | 4320 | -0.0338399373061218 | -5.260844603282869 | 5.260844603282869 | 8.27216779183842 |

[Complete table: 8 rows](../results/tables/t019_full_day_valuation_errors_by_model.csv)


![Figure 1](../figures/figure_01.png)


![Figure 2](../figures/figure_02.png)


### Table 20. Futures × FX input comparison: ASX, R0/A0, 4,320 common intervals; errors in bps

| Valuation | Futures | FX | N | Bias (bps) | RMSE (bps) | Demeaned RMSE (bps) |
| --- | --- | --- | --- | --- | --- | --- |
| P0 | Fixed | Fixed | 4320 | -19.449508680069684 | 22.041743698017672 | 10.370876402358466 |
| P1 | Observed | Fixed | 4320 | 5.927850437245376 | 11.886808757408762 | 10.303242772489611 |
| FX-only diagnostic | Fixed | Observed | 4320 | -30.490218284239482 | 34.43321464600015 | 15.999776868348755 |
| P2 | Observed | Observed | 4320 | -5.153676997642866 | 5.219061227251394 | 0.8235371866319355 |

[Complete table: 4 rows](../results/tables/t020_futures_fx_input_comparison_asx_r0_a0_4_320_common_intervals_errors_in_bps.csv)


### Table 21. Sequential MSE changes: descriptive bias and variance decomposition, not independent causal contributions

| Comparison | MSE decrease (bps squared) | Squared-bias decrease (%) | Variance decrease (%) |
| --- | --- | --- | --- |
| P0 to P1 | 344.54224281389213 | 99.59416711497647 | 0.4058328850234886 |
| P1 to P2 | 114.05762234141082 | 7.5216579428924595 | 92.47834205710751 |

[Complete table: 2 rows](../results/tables/t021_sequential_mse_changes_descriptive_bias_and_variance_decomposition_not_independent_causal_contr.csv)


### Table 22. P2 economic scale: ASX, R0/A0, 10:00–16:00 Sydney

| Measure | Value | Unit |
| --- | --- | --- |
| P2 mean error | -3.3122344713529857 | AUD cents per ETF unit |
| P2 mean error | -3.3122344713529857 | ticks (AUD 0.01 each) |
| Mean market full spread | 1.7289351851852184 | AUD cents per ETF unit |
| P2 below the observed bid | 4319.0 | of 4,320 intervals |
| Demeaned error RMSE | 0.8235371866319355 | bps of market midpoint |

[Complete table: 5 rows](../results/tables/t022_p2_economic_scale_asx_r0_a0_10_00_16_00_sydney.csv)


### Table 23. Baseline pricing by venue and session

| Venue | Time convention | Reference | Session | Pricing model | Measure | Rounding | N | Common N | N individual evaluable | N model valid | N market valid | N observed | N theoretical | N unobserved | N invalid model | N valid model invalid market | N lost to intersection | Common coverage | Bias (AUD/unit) | MAE (AUD/unit) | RMSE (AUD/unit) | Median error AUD | Abs p95 AUD | Max abs error AUD | Max abs time AUD | Bias (bps) | MAE (bps) | RMSE (bps) | Median error bps | Abs p95 bps | Max abs error bps | Max abs time bps |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | A0 | R0 | Full day | T | Valuation | Not rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | -0.0331180582683804 | 0.0331180582683804 | 0.0335385777067054 | -0.0331405045405333 | 0.0415209863913055 | 0.0506839614337621 | 2026-10-09T00:32:20Z | -5.153010380597111 | 5.153010380597111 | 5.218399749183643 | -5.155841746626864 | 6.459520586719917 | 7.885486026256272 | 2026-10-09T00:32:20Z |
| ASX | A0 | R0 | Full day | P0 | Valuation | Not rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | -0.125069114591768 | 0.1276084910832106 | 0.1417696182745553 | -0.1261536053325187 | 0.2311536053325085 | 0.246153605332509 | 2026-10-09T04:13:55Z | -19.449508680069684 | 19.84558255513212 | 22.041743698017672 | -19.628692287617664 | 35.90735616815666 | 38.22854563325191 | 2026-10-09T04:13:55Z |
| ASX | A0 | R0 | Full day | P1 | Valuation | Not rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.0381110387505202 | 0.0715295174103838 | 0.076413811863634 | 0.0751431586532547 | 0.1053504957940077 | 0.1333354449707684 | 2026-10-09T04:56:00Z | 5.927850437245433 | 11.1279157192752 | 11.88680875740874 | 11.691388607937656 | 16.400057149213435 | 20.72195896662809 | 2026-10-09T04:56:00Z |
| ASX | A0 | R0 | Full day | P2 | Valuation | Not rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | -0.0331223447135294 | 0.0331223447135294 | 0.0335428333691769 | -0.0331442929822145 | 0.0415261471825886 | 0.0506859573728775 | 2026-10-09T00:32:20Z | -5.153676997642802 | 5.153676997642802 | 5.219061227251339 | -5.156457761592261 | 6.459692617590292 | 7.885796557429407 | 2026-10-09T00:32:20Z |
| ASX | A0 | R0 | 10:00–10:30 | T | Valuation | Not rounded | 360 | 360 | 360 | 360 | 360 | 360 | 360 | 0 | 0 | 0 | 0 | 1 | -0.0295425750679287 | 0.0295425750679287 | 0.0301769146271895 | -0.0302827275165 | 0.038693379126439 | 0.0435224583518731 | 2026-10-08T23:11:10Z | -4.593434301591133 | 4.593434301591133 | 4.6920158294086605 | -4.709754291161628 | 6.01528844211698 | 6.763922348569925 | 2026-10-08T23:11:10Z |
| ASX | A0 | R0 | 10:00–10:30 | P0 | Valuation | Not rounded | 360 | 360 | 360 | 360 | 360 | 360 | 360 | 0 | 0 | 0 | 0 | 1 | -0.1705147164436177 | 0.1705147164436177 | 0.1718744674669776 | -0.1761536053325016 | 0.1961536053325119 | 0.2011536053325073 | 2026-10-08T23:11:10Z | -26.511573949932195 | 26.511573949932195 | 26.7220463942767 | -27.387065505675015 | 30.487038441484597 | 31.26173056686726 | 2026-10-08T23:11:10Z |
| ASX | A0 | R0 | 10:00–10:30 | P1 | Valuation | Not rounded | 360 | 360 | 360 | 360 | 360 | 360 | 360 | 0 | 0 | 0 | 0 | 1 | -0.0575024071964155 | 0.0575024071964155 | 0.0579563628203185 | -0.0567794247641444 | 0.06895636714124 | 0.0771441199646574 | 2026-10-08T23:13:15Z | -8.940618770208774 | 8.940618770208774 | 9.010976899245707 | -8.82924171836834 | 10.718328614477358 | 11.989139787809064 | 2026-10-08T23:13:15Z |
| ASX | A0 | R0 | 10:00–10:30 | P2 | Valuation | Not rounded | 360 | 360 | 360 | 360 | 360 | 360 | 360 | 0 | 0 | 0 | 0 | 1 | -0.0295455497928572 | 0.0295455497928572 | 0.0301798144195823 | -0.0302856302959853 | 0.0386966094290123 | 0.0435257568193918 | 2026-10-08T23:11:10Z | -4.59389680658655 | 4.59389680658655 | 4.692466661438728 | -4.710103546391094 | 6.015795816853368 | 6.764434970765694 | 2026-10-08T23:11:10Z |

[Complete table: 32 rows](../results/tables/t023_baseline_pricing_by_venue_and_session.csv)


<a id="section-5"></a>

<a id="chapter-5"></a>
## 5. Reference Prices and Timing Sensitivity

### What can a reference mismatch change?

An intraday return depends on its starting reference. If basket and hedge references represent different economic instants, a level difference can remain even when later movements are tracked well. The source reference prices do not establish fully synchronous timestamps for every asset.

| Reference | Futures F₀ (points) | FX X₀ (USD per AUD) | Definition |
|:---|---:|---:|:---|
| R0 | 30,969.5 | 0.69625 | Fixed basket valuation references |
| R1 | 30,976.25 | 0.69605 | Bid/ask midpoint at 19:59:55 UTC |
| R2 | 30,984.875 | 0.69605 | Bid/ask midpoint at 20:00:00 UTC |

The alternative labels are on 8 October 2026. They are snapshots in the supplied files, not newly verified basket closing times. The reference futures and FX values were treated as settlement-type and fixing-type inputs; neither need equal an instantaneous tradable midpoint.

For **P2, X₀ cancels from the valuation formula** when S₀, C₀ and D are fixed. Its R0/R1/R2 differences therefore arise from F₀. Other controls, including P0 and P1, still depend on reference FX. This distinction prevents interpreting a joint reference table as independent futures and FX contributions.

### Reference and timing results

ASX P2 RMSE is 5.219 bps for R0/A0, 7.378 for R1/A0 and 10.147 for R2/A0. The one-bar hedge delay A1 changes R0 RMSE only slightly, to 5.223 bps. In these tests, changing the anchor matters more than a five-second hedge lag.

R0 is the main reference specified by the research design and source inputs; it was not selected by minimising observed error. The results do not justify choosing a new anchor after seeing target-day fit or extrapolating the small delay effect to longer delays and other days. A justified independent correction would require evidence about synchronised basket marks and the futures–spot relationship.


[Back to contents](#contents)


### Table 24. Reference-price timing and source evidence

| Reference | Original label (UTC) | Assumed A0 availability (UTC) | Price convention | Evidence and limitation |
| --- | --- | --- | --- | --- |
| R0 | Exact synchronized timestamp not supplied | Unverified | Futures PX SETTLE; FX WMCO Rate | Source/cache reconciled; synchronization not established |
| R1 | 2026-10-08T19:59:55Z | 2026-10-08T20:00:00Z | NQ/FX Close Bid/Ask midpoint | Original row reconciled; bar endpoints remain assumed |
| R2 | 2026-10-08T20:00:00Z | 2026-10-08T20:00:05Z | NQ/FX Close Bid/Ask midpoint | Original row reconciled; bar endpoints remain assumed |

[Complete table: 3 rows](../results/tables/t024_reference_price_timing_and_source_evidence.csv)


### Table 25. P2 errors by reference price and timing convention

| Venue | Reference | Time convention | N | Bias (bps) | MAE (bps) | RMSE (bps) |
| --- | --- | --- | --- | --- | --- | --- |
| ASX | R0 | A0 | 4320 | -5.153676997642802 | 5.153676997642802 | 5.219061227251339 |
| ASX | R1 | A0 | 4320 | -7.331585627095972 | 7.331585627095972 | 7.377673466279205 |
| ASX | R2 | A0 | 4320 | -10.113087981778053 | 10.113087981778053 | 10.14653089257278 |
| ASX | R0 | A1 | 4320 | -5.154038913041175 | 5.154038913041175 | 5.222793724407115 |
| ASX | R1 | A1 | 4320 | -7.331947463593647 | 7.331947463593647 | 7.380420034998556 |
| ASX | R2 | A1 | 4320 | -10.113449717508194 | 10.113449717508194 | 10.148626238289951 |
| Cboe | R0 | A0 | 4320 | -5.260844603282869 | 5.260844603282869 | 8.27216779183842 |
| Cboe | R1 | A0 | 4320 | -7.43872988057643 | 7.43872988057643 | 9.80149060619586 |

[Complete table: 12 rows](../results/tables/t025_p2_errors_by_reference_price_and_timing_convention.csv)


![Figure 3](../figures/figure_03.png)


### Table 26. Detailed pricing input contributions

| Venue | Time convention | Reference | Session | contribution | N | Mean change AUD | Max abs change AUD | Min change AUD | Max change AUD | Mean change bps | Max abs change bps | Min change bps | Max change bps |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | A0 | R0 | Full day | futures_P1_minus_P0 | 4320 | 0.1631801533422883 | 0.3492459201695936 | -0.0292548472788496 | 0.3492459201695936 | 25.37735911731512 | 54.23915517465346 | -4.55860495190489 | 54.23915517465346 |
| ASX | A0 | R0 | Full day | FX_P2_minus_P1 | 4320 | -0.0712333834640496 | 0.1524419737558418 | -0.1524419737558418 | 0.0507331655774265 | -11.081527434888237 | 23.69134723068487 | -23.69134723068487 | 7.896021407126671 |
| ASX | A0 | R0 | Full day | cash_separation_P2_minus_T | 4320 | -4.286445149035588e-06 | 9.169737694492142e-06 | -9.169737694492142e-06 | 7.700967472601405e-07 | -0.0006666170456898 | 0.0014240934453319 | -0.0014240934453319 | 0.0001199994931453 |
| ASX | A0 | R0 | 10:00–10:30 | futures_P1_minus_P0 | 360 | 0.1130123092472021 | 0.1369541080575942 | 0.0665353606253376 | 0.1369541080575942 | 17.570955179723416 | 21.292616302486664 | 10.354086620811952 | 21.292616302486664 |
| ASX | A0 | R0 | 10:00–10:30 | FX_P2_minus_P1 | 360 | 0.0279568574035583 | 0.0415662786198112 | 0.0138452150274019 | 0.0415662786198112 | 4.346721963622224 | 6.461916614039832 | 2.153121022742299 | 6.461916614039832 |
| ASX | A0 | R0 | 10:00–10:30 | cash_separation_P2_minus_T | 360 | -2.9747249284481667e-06 | 3.604884199148728e-06 | -3.604884199148728e-06 | -1.7512073497982783e-06 | -0.0004625049954161 | 0.0005604608518577 | -0.0005604608518577 | -0.0002725190398067 |
| ASX | A0 | R0 | 10:30–15:30 | futures_P1_minus_P0 | 3600 | 0.1529806296660839 | 0.3388902220177812 | -0.0292548472788496 | 0.3388902220177812 | 23.79597204233844 | 52.63087777881366 | -4.55860495190489 | 52.63087777881366 |
| ASX | A0 | R0 | 10:30–15:30 | FX_P2_minus_P1 | 3600 | -0.0745838557372732 | 0.1520667670322524 | -0.1520667670322524 | 0.0507331655774265 | -11.605009025319315 | 23.686412310319696 | -23.686412310319696 | 7.896021407126671 |

[Complete table: 24 rows](../results/tables/t026_detailed_pricing_input_contributions.csv)


<a id="section-6"></a>

<a id="chapter-6"></a>
## 6. Cost-Based Quoting and Creation Scale

### Why are the model quotes wider than the market?

The cost framework places allowances for creation, hedging and liquidity provision around value. Q0 uses fixed inputs; Q1 replaces only the futures and FX hedge spreads. The comparison tests the effect of these assumptions, not an institution's observed accounts.

### Cost construction and units

For one creation request containing n baskets, each worth K(E) AUD at the reference, the one-sided Q0 rate is

$$h^{Q0}(n)=\frac{1300}{nK_E}+0.000175+ \frac{0.75}{2F_E}+\frac{0.00005}{2X_E}+0.0001+\frac{0.0002}{2}.$$

The cost references are fixed at F_E = 30,969.5 index points and X_E = 0.69625 USD per AUD; K_E = (S₀ + C₀)/X_E is the reference basket value in AUD. These cost inputs remain fixed when the valuation reference is varied. They are distinct from the updated price inputs in Section 3's calculation example.

The terms are the fixed AUD 1,300 creation fee, variable creation charge, futures half-spread, FX half-spread, margin and basis/EFP allowance. The full spreads and basis allowance are halved; the margin is already one-sided. Increasing n spreads the single fixed fee across a larger request. It does not imply that every secondary-market trade triggers a creation.

Q1 replaces the two hedge inputs with supplied bid/ask spreads:

$$h_t^{Q1}(n)=\frac{1300}{nK_E}+0.000175+ \frac{F_{a,t}-F_{b,t}}{2F_{m,t}}+ \frac{X_{a,t}-X_{b,t}}{2X_{m,t}}+0.0001+0.0001.$$

LSEG identifies AUD= as an indicative contributor Super RIC, not a firm executable dealer quote. Its spread is therefore a cost-scenario input, not a measured marginal FX execution cost. See [LSEG's FX feed comparison](https://developers.lseg.com/en/article-catalog/article/Comparative-analysis-of-LSEG-FX-tick-datafeeds-during-periods-of-high-market-volatility) and [AUD= explanation](https://community.developers.lseg.com/discussion/comment/25238/).

Both models begin with symmetric raw quotes:

$$B_t^{raw}=V_t(1-h_t),\quad A_t^{raw}=V_t(1+h_t),\quad W_t^{raw}=2V_th_t.$$

Multiplying h by 10⁴ gives one-sided cost bps; Vh gives AUD per ETF unit. Bid is rounded down and ask up to AUD 0.01. Reported market-relative widths use the venue midpoint as denominator. They are distinct from the hedge-cost rates themselves. The full-day cost summaries average all 4,320 labels.



[Back to contents](#contents)


### Table 32. Full-day cost-based quote errors: rounded quotes (bps)

| Venue | Quote model | Measure | N | Bias (bps) | MAE (bps) | RMSE (bps) |
| --- | --- | --- | --- | --- | --- | --- |
| ASX | P2+Q0 | Centre | 4320 | -5.1549883330067505 | 5.1549883330067505 | 5.2268625962073445 |
| ASX | P2+Q0 | Full spread | 4320 | 9.33533634414309 | 9.33533634414309 | 9.402102421378125 |
| ASX | P2+Q0 | Bid | 4320 | -9.822656505078198 | 9.822656505078198 | 9.876989430955973 |
| ASX | P2+Q0 | Ask | 4320 | -0.48732016093513 | 0.7732991538203586 | 1.1335916156565586 |
| ASX | P2+Q1 | Centre | 4320 | -5.160751454209655 | 5.160751454209655 | 5.2387721698492955 |
| ASX | P2+Q1 | Full spread | 4320 | 11.836933390059524 | 11.836933390059524 | 12.029369396127272 |
| ASX | P2+Q1 | Bid | 4320 | -11.07921814923931 | 11.07921814923931 | 11.16784694236004 |
| ASX | P2+Q1 | Ask | 4320 | 0.7577152408201918 | 1.0941687122467552 | 1.5879314851194235 |

[Complete table: 16 rows](../results/tables/t032_full_day_cost_based_quote_errors_rounded_quotes_bps.csv)


![Figure 4](../figures/figure_04.png)


![Figure 5](../figures/figure_05.png)


### What drives the wider spread?

On ASX, P2+Q0 and P2+Q1 have mean rounded full widths of 12.026 and 14.527 bps, against 2.690 bps observed. Their raw widths are 10.482 and 12.967 bps. The supplied FX input accounts for **98.53% of the increase in the unrounded hedge-spread rate**: 2.450 bps out of 2.486, compared with only 0.037 bps from NQ. The two-by-two hedge-input comparison confirms the same mechanism in the final rounded quotes.

The decomposition reports both the unrounded hedge-rate change and the corresponding model-width change. They have different denominators. A percentage contribution to the unrounded rate must not be applied to rounded width or spread RMSE, where tick effects are nonlinear.

### Why endpoint errors can be misleading

For centre error e(center) = Ĉ − M and full-width error e(width) = Ŵ − W in AUD per unit,

$$e_B=e_c-\frac{e_w}{2},\qquad e_A=e_c+\frac{e_w}{2}.$$

A low centre and an excessive width can offset on the ask while adding on the bid. A close ask alone therefore does not validate the model's centre or cost allowance. Section 11 shows how correcting the centre exposes the width discrepancy.

Increasing creation scale from n = 1 to n = 5, or taking the fixed-fee-zero limit, dilutes only the fixed charge. Variable fees, hedge inputs, margin and basis remain. Actual dealers may net opposing trades, replenish ETF inventory in the secondary market, or hedge aggregate exposure. These mechanisms could reduce the cost allocated to an individual fill; the supplied data do not measure their contributions.

With the fixed creation fee removed, the mean excess rounded full width remains about 7.34 bps for Q0 and 9.80 bps for Q1 on ASX. These are model-minus-market width gaps, not total widths. Section 11 separately removes both fixed and variable creation allocations.


### Table 33. NQ × FX spread assumptions: P2, ASX, R0/A0, one basket; means over 4,320 intervals

| Cost scenario | NQ spread | FX spread | N | Mean raw width (bps) | Mean tick width (bps) | Tick spread RMSE (bps) |
| --- | --- | --- | --- | --- | --- | --- |
| Q0 | Fixed | Fixed | 4320 | 10.481596745314086 | 12.025570974711341 | 9.402102421378101 |
| Input diagnostic | Fixed | Observed | 4320 | 12.930163289349114 | 14.488253686545377 | 11.989769780828604 |
| Input diagnostic | Observed | Fixed | 4320 | 10.518113795839408 | 12.056199810668316 | 9.431201159290433 |
| Q1 | Observed | Observed | 4320 | 12.966680339874433 | 14.527168020627775 | 12.029369396127239 |

[Complete table: 4 rows](../results/tables/t033_nq_fx_spread_assumptions_p2_asx_r0_a0_one_basket_means_over_4_320_intervals.csv)


### Table 34. Q1 minus Q0 before tick rounding: hedge-rate bps and market-midpoint bps are shown separately

| Hedge input | Fixed full rate (bps) | Mean observed full rate (bps) | Rate increase (bps) | Raw-width increase (market bps) | Share of rate increase (%) | Share of raw-width increase (%) |
| --- | --- | --- | --- | --- | --- | --- |
| NQ | 0.24217375159431054 | 0.2787095021561026 | 0.03653575056179204 | 0.03651705052531929 | 1.4694450362416833 | 1.4694495833159202 |
| FX | 0.718132854578097 | 3.167960980220717 | 2.4498281256426204 | 2.448566544035027 | 98.53055496375833 | 98.53055041668412 |

[Complete table: 2 rows](../results/tables/t034_q1_minus_q0_before_tick_rounding_hedge_rate_bps_and_market_midpoint_bps_are_shown_separately.csv)


### Table 35. ASX signed centre, width and endpoint errors

| Quote model | N | Centre bias (bps) | Full-spread bias (bps) | Bid bias (bps) | Ask bias (bps) |
| --- | --- | --- | --- | --- | --- |
| P2+Q0 | 4320 | -5.154988333006711 | 9.335336344143094 | -9.822656505078216 | -0.4873201609351203 |
| P2+Q1 | 4320 | -5.1607514542096276 | 11.83693339005953 | -11.079218149239347 | 0.7577152408201813 |

[Complete table: 2 rows](../results/tables/t035_asx_signed_centre_width_and_endpoint_errors.csv)


### Table 36. Static positions against ASX quotes

| Quote model | N | Bid below market bid | Ask equals market bid | Ask below market bid |
| --- | --- | --- | --- | --- |
| P2+Q0 | 4320 | 4320 | 340 | 4 |
| P2+Q1 | 4320 | 4320 | 72 | 0 |

[Complete table: 2 rows](../results/tables/t036_static_positions_against_asx_quotes.csv)


### Table 37. Removing the fixed creation fee relative to one basket

| Venue | Quote model | N | Mean width reduction (bps) | Remaining excess width (bps) | Share of positive width gap removed (%) |
| --- | --- | --- | --- | --- | --- |
| ASX | P2+Q0 | 4320 | 1.9986228002243085 | 7.336713543918786 | 21.40900497704397 |
| ASX | P2+Q1 | 4320 | 2.034638837359549 | 9.802294552699982 | 17.18849840255598 |
| Cboe | P2+Q0 | 4320 | 1.9986160457015532 | 2.070155146040855 | 31.04863649142568 |
| Cboe | P2+Q1 | 4320 | 2.0346136872640668 | 4.535707577985909 | 22.76830897534529 |

[Complete table: 4 rows](../results/tables/t037_removing_the_fixed_creation_fee_relative_to_one_basket.csv)


### Table 38. Fixed-fee sensitivity: all valuation models

| Venue | Time convention | Reference | Quote model | Baskets per creation request | comparison | interpretation | Rounding | Session | N | N positive base gap | N nonpositive base gap | N base gap near zero | N positive base gap outside zero band | N residual gap near zero | Numeric zero display band AUD | N width reduced | N residual positive | N residual zero | N residual negative | Mean base width AUD | Min base width AUD | Max base width AUD | Mean base width bps | Min base width bps | Max base width bps | Mean scenario width AUD | Min scenario width AUD | Max scenario width AUD | Mean scenario width bps | Min scenario width bps | Max scenario width bps | Mean reduction AUD | Min reduction AUD | Max reduction AUD | Mean width reduction (bps) | Min reduction bps | Max reduction bps | Mean base gap AUD | Min base gap AUD | Max base gap AUD | Mean base gap bps | Min base gap bps | Max base gap bps | Mean residual gap AUD | Min residual gap AUD | Max residual gap AUD | Remaining excess width (bps) | Min residual gap bps | Max residual gap bps | Positive gap coverage mean of defined rows | Positive gap coverage ratio of sums AUD | Positive gap coverage ratio of sums bps | Width reduced fraction |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | A0 | R0 | P2+Q0 | Fixed fee removed | 1_to_infinity | Fixed creation fee removed; other costs unchanged | Outward rounded | Full day | 4320 | 4320 | 0 | 0 | 4320 | 0 | 1e-10 | 3148 | 4320 | 0 | 0 | 0.077287037037037 | 0.07 | 0.08 | 12.025570974711364 | 10.871253300201897 | 12.482446559525666 | 0.0644421296296296 | 0.06 | 0.07 | 10.026948174487057 | 9.318217114458768 | 10.9204368174727 | 0.0128449074074074 | 0.0 | 0.02 | 1.9986228002243085 | 0.0 | 3.1206116398814165 | 0.0599976851851848 | 0.039999999999998 | 0.07000000000001 | 9.335336344143096 | 6.214557601180611 | 10.919585055767104 | 0.0471527777777774 | 0.029999999999998 | 0.06000000000001 | 7.336713543918786 | 4.659470373534052 | 9.359644333514549 | 0.2070502645502659 | 0.2140900497704397 | 0.2140922112011771 | 0.7287037037037037 |
| ASX | A0 | R0 | P2+Q1 | Fixed fee removed | 1_to_infinity | Fixed creation fee removed; other costs unchanged | Outward rounded | Full day | 4320 | 4320 | 0 | 0 | 4320 | 0 | 1e-10 | 4287 | 4320 | 0 | 0 | 0.0933657407407407 | 0.08 | 0.13 | 14.527168020627798 | 12.424289485945025 | 20.27132387338219 | 0.0802893518518518 | 0.06 | 0.12 | 12.492529183268248 | 9.319664492078283 | 18.717828731867105 | 0.0130763888888888 | 0.0 | 0.02 | 2.034638837359549 | 0.0 | 3.1201248049922 | 0.0760763888888885 | 0.049999999999998 | 0.12000000000001 | 11.83693339005953 | 7.768197001475802 | 18.70761555849949 | 0.0629999999999997 | 0.029999999999999 | 0.110000000000009 | 9.802294552699982 | 4.666718519094501 | 17.13262206993365 | 0.1748290527630814 | 0.1718849840255598 | 0.1718890163788711 | 0.9923611111111112 |
| ASX | A0 | R0 | T+Q0 | Fixed fee removed | 1_to_infinity | Fixed creation fee removed; other costs unchanged | Outward rounded | Full day | 4320 | 4320 | 0 | 0 | 4320 | 0 | 1e-10 | 3148 | 4320 | 0 | 0 | 0.077287037037037 | 0.07 | 0.08 | 12.025570862700691 | 10.871253300201897 | 12.482446559525666 | 0.0644375 | 0.06 | 0.07 | 10.026228393547926 | 9.318217114458768 | 10.9204368174727 | 0.012849537037037 | 0.0 | 0.02 | 1.9993424691527648 | 0.0 | 3.1206116398814165 | 0.0599976851851848 | 0.039999999999998 | 0.07000000000001 | 9.335336232132422 | 6.214557601180611 | 10.919585055767104 | 0.0471481481481478 | 0.029999999999998 | 0.06000000000001 | 7.335993762979657 | 4.659470373534052 | 9.359644333514549 | 0.2071164021164035 | 0.2141672132412526 | 0.2141693046117596 | 0.7287037037037037 |
| Cboe | A0 | R0 | P2+Q0 | Fixed fee removed | 1_to_infinity | Fixed creation fee removed; other costs unchanged | Outward rounded | Full day | 4320 | 4299 | 21 | 0 | 4299 | 2 | 1e-10 | 3148 | 4297 | 0 | 23 | 0.077287037037037 | 0.07 | 0.08 | 12.02544837573114 | 10.718934231682104 | 12.482446559525666 | 0.0644421296296296 | 0.06 | 0.07 | 10.026832330029585 | 9.187657912870376 | 10.922140739584956 | 0.0128449074074074 | 0.0 | 0.02 | 1.9986160457015532 | 0.0 | 3.1206116398814165 | 0.026081018518518 | -3.990000000000002 | 0.070000000000009 | 4.0687711917424085 | -620.2393906420025 | 10.902577680867378 | 0.0132361111111106 | -4.000000000000003 | 0.060000000000009 | 2.070155146040855 | -621.6972334473116 | 9.352349777883097 | 0.2998848015596124 | 0.3104863649142568 | 0.3104913456720898 | 0.7287037037037037 |
| Cboe | A0 | R0 | P2+Q1 | Fixed fee removed | 1_to_infinity | Fixed creation fee removed; other costs unchanged | Outward rounded | Full day | 4320 | 4299 | 21 | 0 | 4299 | 0 | 1e-10 | 4287 | 4299 | 0 | 21 | 0.0933657407407407 | 0.08 | 0.13 | 14.526998449238706 | 12.250210550493836 | 20.26974350978405 | 0.0802893518518518 | 0.06 | 0.12 | 12.49238476197464 | 9.318940747068416 | 18.717828731867105 | 0.0130763888888888 | 0.0 | 0.02 | 2.0346136872640668 | 0.0 | 3.1206116398814165 | 0.0421597222222217 | -3.980000000000003 | 0.110000000000009 | 6.5703212652499765 | -618.588747280075 | 17.131287961377353 | 0.0290833333333328 | -3.990000000000003 | 0.100000000000009 | 4.535707577985909 | -620.2393906420025 | 15.57389814670674 | 0.2360536041973601 | 0.2276830897534529 | 0.2276902180341638 | 0.9923611111111112 |
| Cboe | A0 | R0 | T+Q0 | Fixed fee removed | 1_to_infinity | Fixed creation fee removed; other costs unchanged | Outward rounded | Full day | 4320 | 4299 | 21 | 0 | 4299 | 2 | 1e-10 | 3148 | 4297 | 0 | 23 | 0.077287037037037 | 0.07 | 0.08 | 12.0254482917166 | 10.718934231682104 | 12.482446559525666 | 0.0644375 | 0.06 | 0.07 | 10.02611249313295 | 9.187657912870376 | 10.922140739584956 | 0.012849537037037 | 0.0 | 0.02 | 1.9993357985836484 | 0.0 | 3.1206116398814165 | 0.026081018518518 | -3.990000000000002 | 0.070000000000009 | 4.068771107727871 | -620.2393906420025 | 10.902577680867378 | 0.013231481481481 | -4.000000000000003 | 0.060000000000009 | 2.069435309144222 | -621.6972334473116 | 9.352349777883097 | 0.299989477065544 | 0.3105988192296911 | 0.3106037093635969 | 0.7287037037037037 |

[Complete table: 6 rows](../results/tables/t038_fixed_fee_sensitivity_all_valuation_models.csv)


### Table 39. Creation scale: P2 cost quotes

| Venue | Quote model | Baskets per creation request | N | Bias (bps) | MAE (bps) | RMSE (bps) |
| --- | --- | --- | --- | --- | --- | --- |
| ASX | P2+Q0 | 1 | 4320 | 9.33533634414309 | 9.33533634414309 | 9.402102421378125 |
| ASX | P2+Q1 | 1 | 4320 | 11.836933390059524 | 11.836933390059524 | 12.029369396127272 |
| ASX | P2+Q0 | 5 | 4320 | 7.7458951401890435 | 7.7458951401890435 | 7.832385668888995 |
| ASX | P2+Q1 | 5 | 4320 | 10.20064023159392 | 10.20064023159392 | 10.424715686368748 |
| ASX | P2+Q0 | Fixed fee removed | 4320 | 7.3367135439187825 | 7.3367135439187825 | 7.435040353587773 |
| ASX | P2+Q1 | Fixed fee removed | 4320 | 9.802294552699976 | 9.802294552699976 | 10.028208353186892 |
| Cboe | P2+Q0 | 1 | 4320 | 4.0687711917424085 | 8.742822440831166 | 35.71110536212622 |
| Cboe | P2+Q1 | 1 | 4320 | 6.570321265249976 | 11.222955537551716 | 36.1632856378215 |

[Complete table: 12 rows](../results/tables/t039_creation_scale_p2_cost_quotes.csv)


### Table 40. Creation scale: all valuation models

| Venue | Time convention | Reference | Baskets per creation request | Session | Quote model | Measure | Rounding | N | Common N | N individual evaluable | N model valid | N market valid | N observed | N theoretical | N unobserved | N invalid model | N valid model invalid market | N lost to intersection | Common coverage | Bias (AUD/unit) | MAE (AUD/unit) | RMSE (AUD/unit) | Median error AUD | Abs p95 AUD | Max abs error AUD | Max abs time AUD | Bias (bps) | MAE (bps) | RMSE (bps) | Median error bps | Abs p95 bps | Max abs error bps | Max abs time bps |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | A0 | R0 | 1 | Full day | T+Q0 | Full spread | Outward rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.0599976851851848 | 0.0599976851851848 | 0.0604272979152079 | 0.0600000000000039 | 0.070000000000009 | 0.070000000000009 | 2026-10-08T23:06:30Z | 9.335336232132418 | 9.335336232132418 | 9.402102217540804 | 9.335615372647265 | 10.897485794350292 | 10.919585055767085 | 2026-10-09T01:17:55Z |
| ASX | A0 | R0 | 1 | Full day | P2+Q0 | Full spread | Outward rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.0599976851851848 | 0.0599976851851848 | 0.0604272979152079 | 0.0600000000000039 | 0.070000000000009 | 0.070000000000009 | 2026-10-08T23:06:30Z | 9.33533634414309 | 9.33533634414309 | 9.402102421378125 | 9.335615372647265 | 10.897485794350292 | 10.919585055767085 | 2026-10-09T01:17:55Z |
| ASX | A0 | R0 | 1 | Full day | P2+Q1 | Full spread | Outward rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.0760763888888885 | 0.0760763888888885 | 0.0773150421376118 | 0.0700000000000039 | 0.1000000000000091 | 0.1200000000000091 | 2026-10-08T23:19:30Z | 11.836933390059524 | 11.836933390059524 | 12.029369396127272 | 10.902153191781148 | 15.562991206909173 | 18.707615558499473 | 2026-10-09T01:12:00Z |
| ASX | A0 | R0 | 5 | Full day | T+Q0 | Full spread | Outward rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.0497847222222218 | 0.0497847222222218 | 0.0503407371302287 | 0.0500000000000039 | 0.0600000000000091 | 0.0600000000000091 | 2026-10-08T23:06:45Z | 7.74625531053521 | 7.74625531053521 | 7.8327076342697985 | 7.779679477206159 | 9.340702109443308 | 9.359644333514533 | 2026-10-09T01:21:10Z |
| ASX | A0 | R0 | 5 | Full day | P2+Q0 | Full spread | Outward rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.049782407407407 | 0.049782407407407 | 0.05033866785565 | 0.0500000000000039 | 0.0600000000000091 | 0.0600000000000091 | 2026-10-08T23:06:45Z | 7.7458951401890435 | 7.7458951401890435 | 7.832385668888995 | 7.779679477206159 | 9.340702109443308 | 9.359644333514533 | 2026-10-09T01:21:10Z |
| ASX | A0 | R0 | 5 | Full day | P2+Q1 | Full spread | Outward rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.0655601851851848 | 0.0655601851851848 | 0.0670022802265379 | 0.0600000000000039 | 0.0900000000000091 | 0.110000000000009 | 2026-10-08T23:19:30Z | 10.20064023159392 | 10.20064023159392 | 10.424715686368748 | 9.342883836809367 | 14.0045125651613 | 17.148647595291116 | 2026-10-09T01:12:00Z |
| ASX | A0 | R0 | Fixed fee removed | Full day | T+Q0 | Full spread | Outward rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.0471481481481478 | 0.0471481481481478 | 0.0477798772148552 | 0.0499999999999948 | 0.0600000000000091 | 0.0600000000000091 | 2026-10-08T23:06:45Z | 7.335993762979653 | 7.335993762979653 | 7.4342124912952094 | 7.773027594247165 | 9.337794724145189 | 9.359644333514533 | 2026-10-09T01:21:15Z |
| ASX | A0 | R0 | Fixed fee removed | Full day | P2+Q0 | Full spread | Outward rounded | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 4320 | 0 | 0 | 0 | 0 | 1 | 0.0471527777777774 | 0.0471527777777774 | 0.0477852061408748 | 0.0499999999999948 | 0.0600000000000091 | 0.0600000000000091 | 2026-10-08T23:06:45Z | 7.3367135439187825 | 7.3367135439187825 | 7.435040353587773 | 7.773027594247165 | 9.337794724145189 | 9.359644333514533 | 2026-10-09T01:21:15Z |

[Complete table: 18 rows](../results/tables/t040_creation_scale_all_valuation_models.csv)


<a id="section-7"></a>

<a id="chapter-7"></a>
## 7. Market Microstructure and Cross-Venue Evaluation

### What differs across the two venues?

ASX and Cboe quote the same ETF and receive the same independent value. Their displayed liquidity and midpoint benchmarks can nevertheless differ. Comparing the venues tests the sensitivity of measured model error to those benchmarks, not whether they have different fundamental asset values.

### Measurements and their limits

The full quoted spread is ask minus bid; dividing by midpoint expresses it in bps. Displayed depth sums top-of-book bid and ask quantities. Imbalance is their difference divided by their sum. These describe liquidity at each venue's displayed prices, not executable depth at a common price, queue position or private inventory.

Effective spread requires an individual trade price, trade direction and contemporaneous quote reference. Realised spread also needs the correctly matched future midpoint at a stated horizon. Five-second price, volume and count summaries cannot reliably reconstruct that sequence. Consequently, quoted spread and recorded trading coverage are reported separately; neither is a measure of realised dealer profit.

### Results

Mean full spreads are 2.690 bps on ASX and 7.957 on Cboe; median spreads are 3.110 and 6.219 bps. Median displayed depth is larger on Cboe, at 56,498 units versus 26,175 on ASX. The files record positive trade counts in **1,664 ASX intervals and 454 Cboe intervals**. These are counts of intervals, not total trades or volume, and missing trade fields do not prove an absence of trading.

Exact midpoint changes occur in 1,293 of 4,319 ASX adjacent pairs and 1,612 Cboe pairs. A change proportion is neither a tick-level arrival rate nor evidence that unchanged quotes are stale. Spread, depth and trade coverage measure different aspects of market quality.

At 10:00:00, ASX quotes AUD 64.31/64.33 and Cboe 62.30/66.36. Their spreads differ greatly, but their midpoints are only AUD 0.01 apart. At 10:01:05 both bids are 64.32, while asks are 64.33 and 66.29. Cboe's high ask then raises its midpoint by AUD 0.98 relative to ASX. This is quote arithmetic, not evidence of a different value for the ETF's assets.

| Sydney period | Labels per venue | ASX P2 RMSE (bps) | Cboe P2 RMSE (bps) |
|:---|---:|---:|---:|
| 10:00–16:00 | 4,320 | 5.219 | 8.272 |
| 10:00–10:30 | 360 | 4.692 | 23.234 |
| 10:30–15:30 | 3,600 | 5.237 | 5.021 |
| 15:30–16:00 | 360 | 5.531 | 5.405 |

Cboe's larger full-day RMSE is concentrated at the opening; its error is slightly smaller in the later segments. The first 24 labels represent 0.56% of the day but contribute 63.26% of Cboe's bps-squared error sum. The first 21 have extremely wide spreads; the following three have AUD 0.06 spreads and are not the same extreme group. These are descriptive error decompositions, with all observations included.

### How benchmark differences enter the errors

For common value V and errors measured in AUD,

$$e_C-e_A=M_A-M_C.$$

With each venue's own bps denominator,

$$e_C^{bps}-e_A^{bps}=10^4V\frac{M_A-M_C}{M_A M_C}.$$

Returning to errors in AUD per ETF unit, writing d = M(Cboe) − M(ASX) gives

$$\operatorname{MSE}_C-\operatorname{MSE}_A =\overline{d^2}-2\overline{e_A d},$$

on paired observations. The cross term prevents assigning the entire MSE difference to squared midpoint differences. These identities explain how quote structure changes measured valuation error; they do not identify inventory, information or competition effects.


[Back to contents](#contents)


### Table 41. Quoted-spread distributions

| Venue | Session segment | metric | Unit | N | mean | median | p05 | p25 | p75 | p95 | p99 | min | max |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Full day | quoted_spread_aud | AUD_per_ETF_unit | 4320 | 0.0172893518518521 | 0.019999999999996 | 0.0099999999999909 | 0.0100000000000051 | 0.0200000000000102 | 0.0300000000000011 | 0.0300000000000011 | 0.0099999999999909 | 0.0300000000000011 |
| ASX | Full day | Quoted full spread (bps) | bps_of_market_mid | 4320 | 2.6902346305682734 | 3.1104199066867837 | 1.553639400295986 | 1.5565413650875737 | 3.113325031132631 | 4.666718519094834 | 4.672533291799881 | 1.5531567911788642 | 4.6805523051721885 |
| ASX | 10:00–10:30 | quoted_spread_aud | AUD_per_ETF_unit | 360 | 0.0158888888888896 | 0.019999999999996 | 0.0099999999999909 | 0.0100000000000051 | 0.0200000000000102 | 0.0200000000000102 | 0.0300000000000011 | 0.0099999999999909 | 0.0300000000000011 |
| ASX | 10:00–10:30 | Quoted full spread (bps) | bps_of_market_mid | 360 | 2.4705113339563236 | 3.1089693766532305 | 1.5543638765843033 | 1.554847236257623 | 3.10945273631779 | 3.111871790881596 | 4.663816556548952 | 1.5541223094243384 | 4.665992689944963 |
| ASX | 10:30–15:30 | quoted_spread_aud | AUD_per_ETF_unit | 3600 | 0.0174638888888891 | 0.019999999999996 | 0.0099999999999909 | 0.0100000000000051 | 0.0200000000000102 | 0.0300000000000011 | 0.0300000000000011 | 0.0099999999999909 | 0.0300000000000011 |
| ASX | 10:30–15:30 | Quoted full spread (bps) | bps_of_market_mid | 3600 | 2.717942099012277 | 3.1113876789063832 | 1.5546055188503876 | 1.55702608018764 | 3.1138097462238865 | 4.6674445740958594 | 4.6732611574089775 | 1.5531567911788642 | 4.6805523051721885 |
| ASX | 15:30–16:00 | quoted_spread_aud | AUD_per_ETF_unit | 360 | 0.0169444444444454 | 0.019999999999996 | 0.0099999999999909 | 0.0100000000000051 | 0.0200000000000102 | 0.0300000000000011 | 0.0300000000000011 | 0.0099999999999909 | 0.0300000000000011 |
| ASX | 15:30–16:00 | Quoted full spread (bps) | bps_of_market_mid | 360 | 2.6328832427401925 | 3.1065548306921436 | 1.5533980582510143 | 1.553880817342105 | 3.1075201988828827 | 4.662366928277432 | 4.663816556548952 | 1.5533980582510143 | 4.664541708777289 |

[Complete table: 16 rows](../results/tables/t041_quoted_spread_distributions.csv)


![Figure 6](../figures/figure_06.png)


### Table 42. Displayed depth and imbalance distributions

| Venue | Session segment | metric | Unit | N | mean | median | p05 | p25 | p75 | p95 | p99 | min | max |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Full day | bid_size_units | ETF_units | 4320 | 14048.598611111112 | 4321.0 | 6.0 | 330.25 | 22441.5 | 42837.0 | 44056.0 | 1.0 | 52490.0 |
| ASX | Full day | ask_size_units | ETF_units | 4320 | 14878.708333333334 | 5954.0 | 13.950000000000015 | 652.75 | 25729.25 | 42032.0 | 46120.01000000001 | 1.0 | 47993.0 |
| ASX | Full day | top_depth_units | ETF_units | 4320 | 28927.306944444445 | 26175.0 | 654.0 | 20726.0 | 42733.0 | 63207.0 | 83685.11000000002 | 10.0 | 93190.0 |
| ASX | Full day | top_quantity_imbalance | dimensionless | 4320 | -0.0527906560314577 | -0.0607839338334926 | -0.9993606209207202 | -0.9256870079746295 | 0.9060107390817091 | 0.9970345449261794 | 0.9996707450243612 | -0.999956912338152 | 0.999957457670382 |
| ASX | 10:00–10:30 | bid_size_units | ETF_units | 360 | 13190.930555555557 | 17943.0 | 8.0 | 748.0 | 20293.75 | 22605.0 | 41586.0 | 1.0 | 42073.0 |
| ASX | 10:00–10:30 | ask_size_units | ETF_units | 360 | 9315.866666666667 | 3568.0 | 57.0 | 295.0 | 20461.0 | 29650.0 | 30290.0 | 4.0 | 31004.0 |
| ASX | 10:00–10:30 | top_depth_units | ETF_units | 360 | 22506.797222222223 | 21454.0 | 106.4 | 5043.5 | 38113.0 | 48524.1 | 51513.65000000002 | 13.0 | 63433.0 |
| ASX | 10:00–10:30 | top_quantity_imbalance | dimensionless | 360 | 0.1324966786594922 | 0.0728750355247319 | -0.9916452918728516 | -0.2041129892689292 | 0.7887645840731193 | 0.9824960205481778 | 0.9940053149008212 | -0.9999345506904902 | 0.9995068729581458 |

[Complete table: 32 rows](../results/tables/t042_displayed_depth_and_imbalance_distributions.csv)


### Table 43. Full-day microstructure comparison

| Venue | N | Spread mean bps | Spread median bps | Spread max bps | Top displayed depth median units | Positive trade count bars | Trade fields present bars | Midpoint update changed adjacent pairs | Midpoint update eligible adjacent pairs | Midpoint update fraction | Midpoint update method |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | 4320 | 2.690234630568274 | 3.1104199066867837 | 4.6805523051721885 | 26175.0 | 1664 | 1664 | 1293 | 4319 | 0.2993748552905765 | Decimal raw Close Bid/Ask midpoint; first bar excluded |
| Cboe | 4320 | 7.956677183988729 | 6.218905472637788 | 631.1207834602833 | 56498.0 | 454 | 454 | 1612 | 4319 | 0.3732345450335725 | Decimal raw Close Bid/Ask midpoint; first bar excluded |

[Complete table: 2 rows](../results/tables/t043_full_day_microstructure_comparison.csv)


### Table 44. Pricing errors by session

| Venue | Session | N | Label start utc inclusive | Label end utc exclusive | Bias (AUD/unit) | MAE (AUD/unit) | RMSE (AUD/unit) | SSE aud2 | Bias (bps) | MAE (bps) | RMSE (bps) | SSE bps2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Full day | 4320 | 2026-10-08T23:00:00Z | 2026-10-09T05:00:00Z | -0.0331223447135291 | 0.0331223447135291 | 0.0335428333691766 | 4.860525616267754 | -5.153676997642753 | 5.153676997642753 | 5.219061227251289 | 117670.7524052062 |
| ASX | 10:00–10:30 | 360 | 2026-10-08T23:00:00Z | 2026-10-08T23:30:00Z | -0.0295455497928591 | 0.0295455497928591 | 0.0301798144195841 | 0.3278956314241931 | -4.593896806586853 | 4.593896806586853 | 4.692466661438993 | 7926.927612737907 |
| ASX | 10:30–15:30 | 3600 | 2026-10-08T23:30:00Z | 2026-10-09T04:30:00Z | -0.0332693314036978 | 0.0332693314036978 | 0.0336502463559479 | 4.0764206873375555 | -5.177617191125211 | 5.177617191125211 | 5.236856959300955 | 98728.81492384383 |
| ASX | 15:30–16:00 | 360 | 2026-10-09T04:30:00Z | 2026-10-09T05:00:00Z | -0.0352292727325115 | 0.0352292727325115 | 0.035598427614542 | 0.4562092975060056 | -5.474055253874068 | 5.474055253874068 | 5.531478069654435 | 11015.009868624462 |
| ASX | 10:30–16:00 combined | 3960 | 2026-10-08T23:30:00Z | 2026-10-09T05:00:00Z | -0.0334475078881355 | 0.0334475078881355 | 0.0338319897659914 | 4.532629984843561 | -5.204566105920562 | 5.204566105920562 | 5.2643220901465675 | 109743.8247924683 |
| Cboe | Full day | 4320 | 2026-10-08T23:00:00Z | 2026-10-09T05:00:00Z | -0.0338399373061217 | 0.0338399373061217 | 0.0537068926744414 | 12.46073898561398 | -5.260844603282848 | 5.260844603282848 | 8.272167791838372 | 295612.24309773755 |
| Cboe | 10:00–10:30 | 360 | 2026-10-08T23:00:00Z | 2026-10-08T23:30:00Z | -0.0513927720150813 | 0.0513927720150813 | 0.1516388037486182 | 8.277957648832302 | -7.938551557703832 | 7.938551557703832 | 23.2340882220863 | 194336.22798420815 |
| Cboe | 10:30–15:30 | 3600 | 2026-10-08T23:30:00Z | 2026-10-09T04:30:00Z | -0.0320151647370312 | 0.0320151647370312 | 0.0322625796574563 | 3.7471465661533743 | -4.982538389142342 | 4.982538389142342 | 5.021001024214014 | 90757.62462656944 |

[Complete table: 10 rows](../results/tables/t044_pricing_errors_by_session.csv)


![Figure 7](../figures/figure_07.png)


![Figure 8](../figures/figure_08.png)


### Table 46. Opening contribution to squared error

| Venue | Observation window | Squared-error unit | N | Full-day N | Share of full-day observations (fraction) | First label utc | Last label utc | SSE numerator | SSE full day denominator | Share of full-day SSE (fraction) | Spread frequency AUD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | First 21 observations | (AUD per unit)² | 21 | 4320 | 0.0048611111111111 | 2026-10-08T23:00:00Z | 2026-10-08T23:01:40Z | 0.0047491949764725 | 4.860525616267754 | 0.0009770949381641 | '0.01': 8<br>'0.02': 13 |
| ASX | First 21 observations | bps² | 21 | 4320 | 0.0048611111111111 | 2026-10-08T23:00:00Z | 2026-10-08T23:01:40Z | 114.78718731450044 | 117670.7524052062 | 0.0009754946319984 | '0.01': 8<br>'0.02': 13 |
| ASX | Following 3 observations | (AUD per unit)² | 3 | 4320 | 0.0006944444444444 | 2026-10-08T23:01:45Z | 2026-10-08T23:01:55Z | 0.000826166947503 | 4.860525616267754 | 0.0001699748160441 | '0.01': 3 |
| ASX | Following 3 observations | bps² | 3 | 4320 | 0.0006944444444444 | 2026-10-08T23:01:45Z | 2026-10-08T23:01:55Z | 19.96678890134944 | 117670.7524052062 | 0.0001696835321711 | '0.01': 3 |
| ASX | First 24 observations | (AUD per unit)² | 24 | 4320 | 0.0055555555555555 | 2026-10-08T23:00:00Z | 2026-10-08T23:01:55Z | 0.0055753619239755 | 4.860525616267754 | 0.0011470697542083 | '0.01': 11<br>'0.02': 13 |
| ASX | First 24 observations | bps² | 24 | 4320 | 0.0055555555555555 | 2026-10-08T23:00:00Z | 2026-10-08T23:01:55Z | 134.7539762158499 | 117670.7524052062 | 0.0011451781641696 | '0.01': 11<br>'0.02': 13 |
| ASX | First 30 minutes | (AUD per unit)² | 360 | 4320 | 0.0833333333333333 | 2026-10-08T23:00:00Z | 2026-10-08T23:29:55Z | 0.3278956314241931 | 4.860525616267754 | 0.0674609409169154 | '0.01': 157<br>'0.02': 194<br>'0.03': 9 |
| ASX | First 30 minutes | bps² | 360 | 4320 | 0.0833333333333333 | 2026-10-08T23:00:00Z | 2026-10-08T23:29:55Z | 7926.927612737907 | 117670.7524052062 | 0.0673653176401988 | '0.01': 157<br>'0.02': 194<br>'0.03': 9 |

[Complete table: 16 rows](../results/tables/t046_opening_contribution_to_squared_error.csv)


### Table 47. Quote-update sensitivity: ASX P2, R0/A0, full-day and conditional subsets; errors in bps

| Event-count condition | N | Bias (bps) | RMSE (bps) |
| --- | --- | --- | --- |
| All original intervals | 4320 | -5.153676997642866 | 5.219061227251394 |
| NQ and FX: at least one side updates in each | 3714 | -5.1726423010406375 | 5.238170044411615 |
| FX: at least one side updates | 3715 | -5.172426194343927 | 5.237955669351099 |
| FX: neither side updates | 605 | -5.038547632776012 | 5.1015060510325325 |

[Complete table: 4 rows](../results/tables/t047_quote_update_sensitivity_asx_p2_r0_a0_full_day_and_conditional_subsets_errors_in_bps.csv)


<a id="section-8"></a>

<a id="chapter-8"></a>
## 8. Historical Beta: Estimation and Economic Sensitivity

### Does the daily proxy relationship support changing unit beta?

The main valuation assumes that the USD stock basket responds one-for-one to NQ futures. Daily QQQ returns provide a related ETF proxy for examining that assumption, but QQQ is not the exact NDQ creation basket. Daily closing prices can differ in adjustment, timing and fees, and the continuous-futures contract mapping is not fully verified. The main valuation therefore uses β = 1; the regression is a conditional sensitivity analysis.

### Sample and method

Returns have matching start and end dates and are simple price returns: end price divided by start price, minus one. Of 249 numerical candidate intervals, 248 pass the calendar checks. The first 198 return intervals form the training sample, with end dates from 13 October 2025 to 29 July 2026; the final 50 return intervals end from 30 July to 8 October 2026. The target US trade date is excluded. Although estimation uses only training observations, the holdout had already been examined during earlier exploration. It is a chronological evaluation, not a new blind test.

The fitted regression is

$$r_{QQQ,t}=\alpha+\beta r_{NQ,t}+\varepsilon_t.$$

The intercept allows an average historical return difference. The hedge comparison uses only the slope: it asks whether changing NQ exposure improves tracking, rather than carrying a daily intercept into five-second value as an earnable return.

### Estimate and uncertainty

Training gives β̂ = 0.9971, α̂ = 0.111 bps per return interval and R² = 0.9673. The two-sided hypothesis is H₀: β = 1 against H₁: β ≠ 1. Conventional OLS covariance uses residual sum of squares divided by n − k, with k = 2, and a Student-t reference with 196 degrees of freedom.

<details><summary>OLS and Newey–West uncertainty calculations</summary>

Newey–West HAC uses five eligible-return lags, Bartlett weights, correction n/(n − k), no prewhitening and a standard-normal reference. The five lags are observation positions, not a sample of five returns or necessarily five calendar days. For xᵢ = (1, r(NQ, i))ᵀ, residual ε̂ᵢ and qᵢ = xᵢ ε̂ᵢ,

$$\widehat\Omega=\sum_{i=1}^{n}q_iq_i^\top+ \sum_{\ell=1}^{5}\left(1-\frac{\ell}{6}\right) \sum_{i=\ell+1}^{n}(q_iq_{i-\ell}^\top+q_{i-\ell}q_i^\top),$$

$$\widehat{\operatorname{Var}}_{HAC}(\widehat\theta) =\frac{n}{n-k}(X^\top X)^{-1}\widehat\Omega(X^\top X)^{-1}, \qquad\widehat\theta=(\widehat\alpha,\widehat\beta)^\top.$$

The slope standard error comes from the slope-diagonal entry. Both methods use

$$\text{test statistic}=\frac{\widehat\beta-1}{SE(\widehat\beta)},\qquad CI_{95\%}=\widehat\beta\pm c_{.975}SE(\widehat\beta),$$

where c(0.975) is the Student-t quantile for OLS and the standard-normal quantile for HAC.


</details>

| Inference | Slope SE | 95% interval | Test statistic | Two-sided p-value |
|:---|---:|:---|---:|---:|
| Conventional OLS | 0.01309 | [0.97130, 1.02294] | −0.2202 | 0.8259 |
| HAC, 5 return lags | 0.01379 | [0.97009, 1.02414] | −0.2091 | 0.8344 |

Neither test rejects unit beta. This does not prove β = 1: the uncertainty interval is much wider than the point estimate's departure from one, and statistical inference does not repair unresolved source definitions.



[Back to contents](#contents)


### Table 48. Historical-beta scope and data limitations

| Historical proxy analysis | Interpretation |
| --- | --- |
| Main valuation sensitivity | Unit beta (1) |
| Daily QQQ–NQ regression | Conditional sensitivity analysis |
| Unresolved input conventions | Price adjustments, futures rolls and closing times |

[Complete table: 3 rows](../results/tables/t048_historical_beta_scope_and_data_limitations.csv)


### Table 49. Historical sample validation

| Check | Count |
| --- | --- |
| raw_records | 1827 |
| numeric_intervals | 249 |
| calendar_screened | 248 |
| calendar_excluded | 1 |
| Intervals with fully verified source conventions | 0 |
| train | 198 |
| holdout | 50 |

[Complete table: 7 rows](../results/tables/t049_historical_sample_validation.csv)


### Table 50. Historical training and holdout samples

| Training / holdout | Dates and interval counts |
| --- | --- |
| rule | First 80% training; final 20% evaluation |
| train | N: 198<br>First start: 2025-10-10<br>First end: 2025-10-13<br>Last end: 2026-07-29 |
| holdout | N: 50<br>First start: 2026-07-29<br>First end: 2026-07-30<br>Last end: 2026-10-08 |

[Complete table: 3 rows](../results/tables/t050_historical_training_and_holdout_samples.csv)


### Table 51. Historical training regression estimates

| OLS parameter | Estimate |
| --- | --- |
| Training-estimated beta | 0.997116948119676 |
| alpha (bps/interval) | 0.11091594873778457 |
| R² | 0.9673156054902414 |
| n / residual df | 198 / 196 |

[Complete table: 4 rows](../results/tables/t051_historical_training_regression_estimates.csv)


### Table 52. Historical-beta uncertainty and unit-beta tests

| method | beta | SE | CI95 low | CI95 high | H0 beta1 statistic | Two sided p | reference |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Conventional OLS | 0.997116948119676 | 0.013091945455383702 | 0.9712977828153632 | 1.0229361134239887 | -0.2202156959902724 | 0.8259323755273685 | Student’s t |
| HAC (5 return lags) | 0.997116948119676 | 0.013788540757264347 | 0.9700919048360752 | 1.0241419914032768 | -0.20909042741198705 | 0.8343776473703154 | Standard normal |

[Complete table: 2 rows](../results/tables/t052_historical_beta_uncertainty_and_unit_beta_tests.csv)


![Figure 9](../figures/figure_09.png)


### Holdout performance and influential observations

The holdout errors are r(QQQ) − r(NQ) and r(QQQ) − β̂ r(NQ). Their tracking error is the sample standard deviation, with N − 1 in the denominator and no annualisation; it is not official NDQ total-return tracking error. RMSE falls from 17.136 to 16.999 bps and tracking error from 17.300 to 17.164 bps.

The small RMSE improvement does not extend to typical absolute errors: MAE rises from 5.561 to 5.614 bps and median absolute error from 3.347 to 3.435 bps. The **18–21 September interval accounts for 94.76% of unit-beta holdout squared error and 113.95% of the net improvement**. The percentage exceeds 100 because the other intervals offset part of that gain. Across those other 49 intervals, keeping the original trained beta without refitting, RMSE rises from 3.964 to 4.048 bps. All 50 remain in the main result. This concentration limits evidence for a general improvement and does not prove a futures-roll cause.

### Intraday sensitivity

For a fixed alternative beta,

$$\Delta V_t=\frac{S_0}{D X_t}(\widehat\beta-1) \left(\frac{F_t}{F_0}-1\right).$$

The fitted point estimate changes value by at most about AUD 0.001005 per unit. ASX P2 RMSE rises from 5.219 to 5.292 bps. Despite sub-cent centre changes, a rounded side changes at 374 Q0 and 383 Q1 labels because values cross tick boundaries.

Substituting the lower endpoint of the training HAC interval gives a maximum absolute value change of AUD 0.010424, with 67 labels above one cent. A sub-tick point-estimate effect therefore does not imply that parameter uncertainty remains below a tick. These endpoint substitutions hold other inputs fixed and are not a 95% confidence interval for true NDQ NAV. Costs and hedge sizing are unchanged.


### Table 53. Historical holdout errors by beta assumption

| scenario | N | Bias (bps) | Tracking error (bps) | RMSE (bps) |
| --- | --- | --- | --- | --- |
| Unit beta | 50 | -0.5854177207333905 | 17.30027976401046 | 17.13640569730181 |
| Training-estimated beta | 50 | -0.5116348250719559 | 17.163590032788726 | 16.998788678949985 |

[Complete table: 2 rows](../results/tables/t053_historical_holdout_errors_by_beta_assumption.csv)


### Table 56. Intraday beta sensitivity: valuation changes

| Venue | N | Mean delta AUD | Min delta AUD | Max delta AUD | Max abs delta AUD | Max abs delta label utc | Max abs delta bps market |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | 4320 | -0.0004697000888856275 | -0.001004801521983158 | 8.438566253757457e-05 | 0.001004801521983158 | 2026-10-09T04:35:10Z | 0.15604931231296132 |
| Cboe | 4320 | -0.0004697000888856275 | -0.001004801521983158 | 8.438566253757457e-05 | 0.001004801521983158 | 2026-10-09T04:35:10Z | 0.15603719574239583 |

[Complete table: 2 rows](../results/tables/t056_intraday_beta_sensitivity_valuation_changes.csv)


### Table 57. Intraday beta sensitivity: pricing errors

| Venue | Session | Scenario id | N | Bias (AUD/unit) | MAE (AUD/unit) | RMSE (AUD/unit) | Bias (bps) | MAE (bps) | RMSE (bps) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Full day | P2 | 4320 | -0.03312234471352945 | 0.03312234471352945 | 0.03354283336917697 | -5.153676997642802 | 5.153676997642802 | 5.219061227251339 |
| ASX | Full day | P2 with training-estimated beta | 4320 | -0.033592044802415 | 0.033592044802415 | 0.034010504735551936 | -5.226723560640019 | 5.226723560640019 | 5.291753820627639 |
| Cboe | Full day | P2 | 4320 | -0.03383993730612185 | 0.03383993730612185 | 0.05370689267444181 | -5.260844603282868 | 5.260844603282868 | 8.27216779183842 |
| Cboe | Full day | P2 with training-estimated beta | 4320 | -0.0343096373950074 | 0.0343096373950074 | 0.05400388928386252 | -5.333890711547487 | 5.333890711547487 | 8.318741011642164 |

[Complete table: 4 rows](../results/tables/t057_intraday_beta_sensitivity_pricing_errors.csv)


### Table 58. Intraday beta sensitivity: rounded quote changes

| Venue | Quote model id | N | Any side changed | Any side changed percent | Bid changed | Ask changed | Both sides changed | Center below one tick but quote changed | Delta counts AUD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Q0 | 4320 | 374 | 8.657407407407407 | 175 | 199 | 0 | 374 | Bid / '-0.01': 175<br>Bid / '0.00': 4145<br>Ask / '-0.01': 199<br>Ask / '0.00': 4121<br>Full spread / '-0.01': 199<br>Full spread / '0.00': 3946<br>Full spread / '0.01': 175 |
| ASX | Q1 | 4320 | 383 | 8.86574074074074 | 190 | 218 | 25 | 383 | Bid / '-0.01': 190<br>Bid / '0.00': 4130<br>Ask / '-0.01': 218<br>Ask / '0.00': 4102<br>Full spread / '-0.01': 193<br>Full spread / '0.00': 3962<br>Full spread / '0.01': 165 |
| Cboe | Q0 | 4320 | 374 | 8.657407407407407 | 175 | 199 | 0 | 374 | Bid / '-0.01': 175<br>Bid / '0.00': 4145<br>Ask / '-0.01': 199<br>Ask / '0.00': 4121<br>Full spread / '-0.01': 199<br>Full spread / '0.00': 3946<br>Full spread / '0.01': 175 |
| Cboe | Q1 | 4320 | 383 | 8.86574074074074 | 190 | 218 | 25 | 383 | Bid / '-0.01': 190<br>Bid / '0.00': 4130<br>Ask / '-0.01': 218<br>Ask / '0.00': 4102<br>Full spread / '-0.01': 193<br>Full spread / '0.00': 3962<br>Full spread / '0.01': 165 |

[Complete table: 4 rows](../results/tables/t058_intraday_beta_sensitivity_rounded_quote_changes.csv)


### Table 59. Historical hedge errors: all 50 chronological holdout intervals; bps, no intercept subtraction

| Beta specification | N | RMSE (bps) | MAE (bps) | Median absolute error (bps) | Tracking error (bps) | Beta |
| --- | --- | --- | --- | --- | --- | --- |
| Unit beta | 50 | 17.136405697301598 | 5.560522926894906 | 3.347477987173386 | 17.300279764010245 | 1.0 |
| Training beta | 50 | 16.99878867894978 | 5.613779506191874 | 3.434852306743383 | 17.163590032788523 | 0.9971169481196762 |

[Complete table: 2 rows](../results/tables/t059_historical_hedge_errors_all_50_chronological_holdout_intervals_bps_no_intercept_subtraction.csv)


### Table 60. Influence of 18–21 September: original training beta fixed; all 50 remain the main evaluation

| Sample | N | Unit-beta RMSE (bps) | Training-beta RMSE (bps) | Unit-beta SSE share (%) |
| --- | --- | --- | --- | --- |
| All holdout intervals (main comparison) | 50 | 17.136405697301598 | 16.99878867894978 | 100.0 |
| 2026-09-18 to 2026-09-21 | 1 | 117.95228717553785 | 116.81218720637133 | 94.755244833067 |
| Other intervals (influence diagnostic; no refit) | 49 | 3.96432551121589 | 4.047810563757366 | 5.244755166933004 |

[Complete table: 3 rows](../results/tables/t060_influence_of_18_21_september_original_training_beta_fixed_all_50_remain_the_main_evaluation.csv)


### Table 61. Conditional beta sensitivity: ASX R0/A0, 4,320 intervals; other valuation inputs fixed

| Fixed beta scenario | Beta | N | Maximum absolute change (AUD) | Changes above one tick |
| --- | --- | --- | --- | --- |
| Training point estimate | 0.9971169481196762 | 4320 | 0.0010048015219830805 | 0 |
| HAC interval lower endpoint | 0.9700919048360754 | 4320 | 0.010423572237954743 | 67 |
| HAC interval upper endpoint | 1.024141991403277 | 4320 | 0.008413969193988582 | 0 |

[Complete table: 3 rows](../results/tables/t061_conditional_beta_sensitivity_asx_r0_a0_4_320_intervals_other_valuation_inputs_fixed.csv)


<a id="section-9"></a>

<a id="chapter-9"></a>
## 9. Directional Valuation and Two-Sided Cost Mapping

### Does choosing the correct hedge side change the conclusions?

Midpoint inputs suppress which side of each hedge market is relevant. Define

$$g(F,X)=\frac{S_0(F/F_0)+C_0}{D X},\quad L_t=g(F_{b,t},X_{a,t}),\quad U_t=g(F_{a,t},X_{b,t}),\quad V_t=g(F_{m,t},X_{m,t}).$$

With positive exposure, AUD value rises with futures and falls with USD-per-AUD FX. Lower value therefore uses futures bid and FX ask; upper value uses futures ask and FX bid. This represents the relevant sell/buy conversion directions, so Lₜ ≤ Vₜ ≤ Uₜ. P-D reports both the interval and its centre. It is a directional price proxy, not a statistical confidence interval or an executable arbitrage bound.

### Valuation result

Reciprocal FX conversion means that averaging the two mapped values differs slightly from mapping the two midpoints. The maximum P-D centre change is only AUD 0.00001250 per unit, far too small to explain the persistent level difference. This small effect concerns the interval centre: the directional interval itself has mean width about AUD 0.02214 per unit.

### Quoting method and result

Q-D applies the directional offsets once:

$$B_t=L_t-V_tc,\qquad A_t=U_t+V_tc.$$

Here c includes creation charges, margin and basis, but excludes the hedge half-spreads already represented in Lₜ and Uₜ. Adding Q1's hedge spreads again would double-count them. The slight asymmetry around P2 arises from the mapping, not an estimated inventory adjustment.

Q-D does not resolve the excessive width, and its rounded ASX spread MAE is marginally worse than Q1's. One bid and three asks differ at tick boundaries despite the very small continuous changes. These comparisons clarify hedge direction and rounding without establishing a material improvement in market fit.


[Back to contents](#contents)


### Table 62. Directional valuation errors against P2

| Venue | Session | Model | Unit | N | Bias | MAE | RMSE |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Full day | P2 | bps relative to own-venue midpoint | 4320 | -5.153676997642804 | 5.153676997642804 | 5.2190612272513395 |
| ASX | Full day | Directional valuation | bps relative to own-venue midpoint | 4320 | -5.153320197688055 | 5.153320197688055 | 5.218708955806084 |
| Cboe | Full day | P2 | bps relative to own-venue midpoint | 4320 | -5.26084460328287 | 5.26084460328287 | 8.272167791838426 |
| Cboe | Full day | Directional valuation | bps relative to own-venue midpoint | 4320 | -5.260487807510467 | 5.260487807510467 | 8.27194066549138 |

[Complete table: 4 rows](../results/tables/t062_directional_valuation_errors_against_p2.csv)


### Table 63. Market midpoints relative to directional valuation intervals

| Venue | Session | N | Market mid within count | Market mid within fraction | Mean distance AUD | Max distance AUD | Mean distance own mid bps | Mean proxy width AUD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Full day | 4320 | 22 | 0.0050925925925925 | 0.0220628212030998 | 0.043674373474374 | 3.432952650720258 | 0.0221411528178949 |
| Cboe | Full day | 4320 | 18 | 0.0041666666666666 | 0.02277734680251 | 0.993766263910191 | 3.5396633687510395 | 0.0221411528178949 |

[Complete table: 2 rows](../results/tables/t063_market_midpoints_relative_to_directional_valuation_intervals.csv)


### Table 64. Directional quotes: changes from Q1 after rounding

| Venue | N | Either tick changed | Bid tick changed | Ask tick changed | Center delta mean AUD | Center delta max abs AUD |
| --- | --- | --- | --- | --- | --- | --- |
| ASX | 4320 | 4 | 1 | 3 | 2.2933828659420996e-06 | 1.2496193388583984e-05 |
| Cboe | 4320 | 4 | 1 | 3 | 2.2933828659420996e-06 | 1.2496193388583984e-05 |

[Complete table: 2 rows](../results/tables/t064_directional_quotes_changes_from_q1_after_rounding.csv)


![Figure 10](../figures/figure_10.png)


### Table 65. Directional full-spread errors after rounding

| Venue | Session | Model | Rounding | Measure | Unit | N | Bias | MAE | RMSE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Full day | Q0 | Outward rounded | Full spread | bps relative to own-venue midpoint | 4320 | 9.335336344143096 | 9.335336344143096 | 9.402102421378128 |
| ASX | Full day | Q1 | Outward rounded | Full spread | bps relative to own-venue midpoint | 4320 | 11.83693339005953 | 11.83693339005953 | 12.029369396127274 |
| ASX | Full day | Directional cost quotes | Outward rounded | Full spread | bps relative to own-venue midpoint | 4320 | 11.83765378698391 | 11.83765378698391 | 12.030208084995282 |
| Cboe | Full day | Q0 | Outward rounded | Full spread | bps relative to own-venue midpoint | 4320 | 4.0687711917424085 | 8.742822440831164 | 35.71110536212622 |
| Cboe | Full day | Q1 | Outward rounded | Full spread | bps relative to own-venue midpoint | 4320 | 6.570321265249976 | 11.222955537551716 | 36.1632856378215 |
| Cboe | Full day | Directional cost quotes | Outward rounded | Full spread | bps relative to own-venue midpoint | 4320 | 6.571041718249463 | 11.223675990551204 | 36.1635026549772 |

[Complete table: 6 rows](../results/tables/t065_directional_full_spread_errors_after_rounding.csv)


### Table 66. ASX: directional quote errors

| Model | Rounding | N | Bias · ask | Bias · bid | Bias · center | Bias · spread | MAE · ask | MAE · bid | MAE · center | MAE · spread | RMSE · ask | RMSE · bid | RMSE · center | RMSE · spread |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q0 | Before rounding | 4320 | -1.257995940269851 | -9.049358055015668 | -5.153676997642804 | 7.791362114745818 | 1.3708979211706889 | 9.049358055015668 | 5.153676997642804 | 7.791362114745818 | 1.5636396731468751 | 9.098847470050972 | 5.2190612272513395 | 7.843059877764069 |
| Q0 | Outward rounded | 4320 | -0.4873201609351202 | -9.822656505078214 | -5.154988333006711 | 9.335336344143096 | 0.7732991538206306 | 9.822656505078214 | 5.154988333006711 | 9.335336344143096 | 1.1335916156565355 | 9.876989430955993 | 5.226862596207302 | 9.402102421378128 |
| Q1 | Before rounding | 4320 | -0.0154541429896754 | -10.291899852295844 | -5.153676997642804 | 10.276445709306168 | 1.064942942576751 | 10.291899852295844 | 5.153676997642804 | 10.276445709306168 | 1.3235200155859097 | 10.37727671387734 | 5.2190612272513395 | 10.48450065958716 |
| Q1 | Outward rounded | 4320 | 0.7577152408201813 | -11.079218149239347 | -5.160751454209627 | 11.83693339005953 | 1.0941687122470023 | 11.079218149239347 | 5.160751454209627 | 11.83693339005953 | 1.5879314851194235 | 11.167846942360082 | 5.238772169849259 | 12.029369396127274 |
| Directional cost quotes | Before rounding | 4320 | -0.0151009069371431 | -10.291539488438875 | -5.153320197688055 | 10.276438581501736 | 1.0651273714718608 | 10.291539488438875 | 5.153320197688055 | 10.276438581501736 | 1.3237880837564326 | 10.376884680815998 | 5.218708955806084 | 10.484493715848078 |
| Directional cost quotes | Outward rounded | 4320 | 0.7587958361130093 | -11.078857950870905 | -5.1600310573789905 | 11.83765378698391 | 1.0952493075398302 | 11.078857950870905 | 5.1600310573789905 | 11.83765378698391 | 1.58916677800135 | 11.167420338287751 | 5.2380232328696374 | 12.030208084995282 |

[Complete table: 6 rows](../results/tables/t066_asx_directional_quote_errors.csv)


### Table 67. Cboe: directional quote errors

| Model | Rounding | N | Bias · ask | Bias · bid | Bias · center | Bias · spread | MAE · ask | MAE · bid | MAE · center | MAE · spread | RMSE · ask | RMSE · bid | RMSE · center | RMSE · spread |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q0 | Before rounding | 4320 | -3.9984410159617374 | -6.523248190603981 | -5.26084460328287 | 2.5248071746422434 | 4.001566139968028 | 8.29849855796707 | 5.26084460328287 | 7.213446889694917 | 21.246609099698347 | 17.826945047514123 | 8.272167791838426 | 35.562925864158494 |
| Q0 | Outward rounded | 4320 | -3.227772029662061 | -7.296543221404469 | -5.262157625533277 | 4.0687711917424085 | 3.23497773517994 | 9.067416075043292 | 5.262157625533277 | 8.742822440831164 | 21.115690350129277 | 18.130723790603376 | 8.275083112611485 | 35.71110536212622 |
| Q1 | Before rounding | 4320 | -2.7559144580935815 | -7.765774748472136 | -5.26084460328287 | 5.009860290378556 | 2.9875603196168905 | 9.534927655095585 | 5.26084460328287 | 9.67691221501158 | 21.078198441949063 | 18.35354002055437 | 8.272167791838426 | 35.89666727961298 |
| Q1 | Outward rounded | 4320 | -1.9827597904479708 | -8.553081055697946 | -5.267920423072971 | 6.570321265249976 | 2.5186483254539045 | 10.316758115805834 | 5.267920423072971 | 11.222955537551716 | 21.01000930837708 | 18.699928281476193 | 8.283000507337693 | 36.1632856378215 |
| Directional cost quotes | Before rounding | 4320 | -2.755561226176726 | -7.765414388844185 | -5.260487807510467 | 5.0098531626674605 | 2.9875162652036615 | 9.534568695074595 | 5.260487807510467 | 9.676905167968776 | 21.078174888113985 | 18.353361462112375 | 8.27194066549138 | 35.89666638633879 |
| Directional cost quotes | Outward rounded | 4320 | -1.9816791671023175 | -8.55272088535178 | -5.26720002622706 | 6.571041718249463 | 2.519008944191529 | 10.316397945459666 | 5.26720002622706 | 11.223675990551204 | 21.010022678129292 | 18.699703519115005 | 8.28252686382723 | 36.1635026549772 |

[Complete table: 6 rows](../results/tables/t067_cboe_directional_quote_errors.csv)


<a id="section-10"></a>

<a id="chapter-10"></a>
## 10. Market-Implied Pricing: Do Past Level Differences Help?

### A separate forecasting question

The persistent P2–market gap motivates a forecast of the next observed market midpoint. P-M uses past market-level information, so its accuracy concerns market prediction rather than independent fundamental value.

### Information available at the decision

A target labelled t is assumed available at t + 5 seconds, while the forecast is formed at t. Hedge inputs labelled t − 5 are available at the decision boundary. Strict NDQ history is older: its latest label is t − 10. Boundary persistence separately uses the NDQ quote labelled t − 5.

| Item | Example in Sydney time |
|:---|:---|
| Forecast decision and target label | 10:00:10 |
| Target Close information assumed available | 10:00:15 |
| Latest available hedge label | 10:00:05, available at 10:00:10 |
| Latest strict NDQ-history label | 10:00:00, available at 10:00:05 |
| Boundary NDQ-history label | 10:00:05, available at 10:00:10 |

These are bar-availability assumptions, not measured feed delays. Let Hₜ be the independent value using available hedge inputs (labelled P2_F in the results), and let bⱼ be an already observed ASX midpoint minus the same-label P2 value. Then

$$P\!M_t=H_t+a_t.$$

FIXED uses the median gap from the first 360 session labels after all are strictly available. ROLL uses 60 consecutive eligible past labels through t − 10, spanning five minutes. A gap-transport control adds only the latest strict gap to Hₜ; it tests whether smoothing a history of gaps improves on simply carrying the last one forward.

ROLL uses Hₜ alone for 61 initial targets and starts at 10:05:05; FIXED does so for 361 targets and starts at 10:30:05. Missing windows are not filled by skipping gaps. All 4,320 labels remain. The three two-hour phases are chronological, but the day was previously inspected; this is same-day exploratory evaluation, not cross-day or blind validation.

### Results against simple benchmarks

In the ASX 14:00–16:00 phase, P2_F RMSE is 5.314 bps, compared with 1.008 for FIXED and 0.798 for ROLL. Strict midpoint persistence achieves 0.723, boundary persistence 0.550, and strict gap transport 0.777 bps. Much of P-M's improvement over P2_F therefore comes from knowing past NDQ prices; the principal window does not establish an advantage from smoothing the gap.

The conclusion also depends on the window and loss measure. On the supplementary 3,959-label common mature ASX sample, ROLL lowers RMSE from 0.846 to 0.785 bps relative to strict persistence, but raises MAE from 0.489 to 0.626 bps. Lower squared-error loss is not a general improvement across error measures.

For Cboe in the final phase, the common ASX-derived ROLL forecast has RMSE 0.788 bps. Cboe's own strict midpoint persistence achieves 0.670 bps and its boundary persistence 0.531 bps. The ASX lag is a cross-venue benchmark; Cboe's own strict lag is the more direct same-information comparison.

### Meaning

No full-day mean error is inserted into the forecasts. The fixed opening correction of about AUD 0.030286 describes a previously observed market–model difference, not an identified fundamental premium. Market history is useful, but these results do not show a stable advantage over carefully timed persistence.


[Back to contents](#contents)


### Table 68. Forward midpoint errors: 14:00–16:00

| Venue | Model | N | Bias | MAE | RMSE |
| --- | --- | --- | --- | --- | --- |
| ASX | Strict gap transport | 1440 | -0.0104668524476701 | 0.5795758010964284 | 0.7770291062222018 |
| Cboe | Strict gap transport | 1440 | 0.0856226310763858 | 0.8059242062104911 | 1.012366781635819 |
| ASX | ASX boundary persistence | 1440 | -0.0097026896864406 | 0.240765852843283 | 0.5496719569901638 |
| Cboe | ASX boundary persistence | 1440 | 0.0863919245494569 | 0.6769345717554239 | 0.9087732676355296 |
| ASX | ASX strict persistence | 1440 | -0.0188691959731227 | 0.3751756944879325 | 0.7233652951172098 |
| Cboe | ASX strict persistence | 1440 | 0.07722235635148 | 0.7508913294745478 | 0.9928510270888188 |
| ASX | Own-venue boundary persistence | 1440 | -0.0097026896864406 | 0.240765852843283 | 0.5496719569901638 |
| Cboe | Own-venue boundary persistence | 1440 | -0.0086246129746324 | 0.28827535748743 | 0.5310330747391906 |

[Complete table: 20 rows](../results/tables/t068_forward_midpoint_errors_14_00_16_00.csv)


### Table 69. ASX: forward midpoint errors by session

| Evaluation period | Model | N | Bias | MAE | RMSE |
| --- | --- | --- | --- | --- | --- |
| Full day | Strict gap transport | 4320 | -0.0032617056920475 | 0.6231352864999651 | 0.8252435714413103 |
| 10:00–10:30 | Strict gap transport | 360 | 0.0061855635184323 | 0.5624922349501116 | 0.7825658584095492 |
| 10:30–15:30 | Strict gap transport | 3600 | -0.0049462214480656 | 0.6342515200519956 | 0.834040497458465 |
| 15:30–16:00 | Strict gap transport | 360 | 0.0041361826576528 | 0.5726160025295154 | 0.7769675602665753 |
| Full day | ASX boundary persistence | 4320 | -0.0018059385937925 | 0.3177679041609324 | 0.6367497790275365 |
| 10:00–10:30 | ASX boundary persistence | 360 | 0.0191353540229372 | 0.283215890901223 | 0.5932177285890686 |
| 10:30–15:30 | ASX boundary persistence | 3600 | -0.0045137709356426 | 0.3279644086371364 | 0.6484565317800436 |
| 15:30–16:00 | ASX boundary persistence | 360 | 0.0043310922079787 | 0.2503548726586019 | 0.5554613969530173 |

[Complete table: 40 rows](../results/tables/t069_asx_forward_midpoint_errors_by_session.csv)


### Table 70. Cboe: forward midpoint errors by session

| Evaluation period | Model | N | Bias | MAE | RMSE |
| --- | --- | --- | --- | --- | --- |
| Full day | Strict gap transport | 4320 | -0.1103768721855453 | 1.1104947658175353 | 6.552826284305716 |
| 10:00–10:30 | Strict gap transport | 360 | -3.3392321422108244 | 4.1947890983948755 | 22.436682742198755 |
| 10:30–15:30 | Strict gap transport | 3600 | 0.1902620943344165 | 0.8270183494539797 | 1.0346311255245757 |
| 15:30–16:00 | Strict gap transport | 360 | 0.1120887326401144 | 0.8609645968757551 | 1.079370008075302 |
| Full day | ASX boundary persistence | 4320 | -0.1089198079051194 | 0.982476097363042 | 6.533847071974945 |
| 10:00–10:30 | ASX boundary persistence | 360 | -3.3263308844551727 | 4.03903576857795 | 22.409567070191265 |
| 10:30–15:30 | ASX boundary persistence | 3600 | 0.1907005755811223 | 0.702121458348806 | 0.9570503832712702 |
| 15:30–16:00 | ASX boundary persistence | 360 | 0.1122874337825166 | 0.7294628162904925 | 0.9724916888432632 |

[Complete table: 40 rows](../results/tables/t070_cboe_forward_midpoint_errors_by_session.csv)


### Table 71. ASX forward midpoint errors: common mature sample

| Model | N | Bias | MAE | RMSE |
| --- | --- | --- | --- | --- |
| ASX boundary persistence | 3959 | -0.003710629495691 | 0.3209900543699893 | 0.6406414512192372 |
| ASX strict persistence | 3959 | -0.0074265220772589 | 0.4894312052108876 | 0.8459194636973638 |
| Rolling market-gap correction | 3959 | -0.0185682588946826 | 0.6259017215448182 | 0.7846233599703043 |

[Complete table: 3 rows](../results/tables/t071_asx_forward_midpoint_errors_common_mature_sample.csv)


![Figure 11](../figures/figure_11.png)


### Table 72. Forward midpoint comparisons: 14:00–16:00 Sydney, 1,440 targets per venue; errors in bps

| Venue | Method | N | MAE (bps) | RMSE (bps) |
| --- | --- | --- | --- | --- |
| ASX | Forward P2 | 1440 | 5.2451836761254125 | 5.314086513408501 |
| ASX | Fixed market-gap correction | 1440 | 0.8270256607424911 | 1.0083378724786556 |
| ASX | Rolling market-gap correction | 1440 | 0.6452080376893389 | 0.7975117955477418 |
| ASX | Strict latest ASX gap | 1440 | 0.5795758010964284 | 0.7770291062222018 |
| ASX | Strict ASX midpoint persistence (cross-venue for Cboe) | 1440 | 0.37517569448793237 | 0.7233652951172098 |
| ASX | Strict own-market midpoint persistence | 1440 | 0.37517569448793237 | 0.7233652951172098 |
| ASX | Boundary own-market midpoint persistence | 1440 | 0.24076585284328308 | 0.5496719569901638 |
| Cboe | Forward P2 | 1440 | 5.149177995116754 | 5.194742949153638 |

[Complete table: 14 rows](../results/tables/t072_forward_midpoint_comparisons_14_00_16_00_sydney_1_440_targets_per_venue_errors_in_bps.csv)


### Table 73. ASX common mature sample: 10:30:05–15:59:55, 3,959 targets; errors in bps

| Method | N | MAE (bps) | RMSE (bps) |
| --- | --- | --- | --- |
| Strict own-market midpoint persistence | 3959 | 0.4894312052108877 | 0.8459194636973638 |
| Rolling market-gap correction | 3959 | 0.6259017215448182 | 0.7846233599703043 |

[Complete table: 2 rows](../results/tables/t073_asx_common_mature_sample_10_30_05_15_59_55_3_959_targets_errors_in_bps.csv)


<a id="section-11"></a>

<a id="chapter-11"></a>
## 11. Cost Allocation and Market-Quote Prediction

### Two explanations of excessive quote width

Q-E varies which costs are allocated to a hypothetical quote. Q-M predicts the width observed in the market. The former is an economic scenario; the latter is a forecasting task. Both are evaluated against strong past-quote benchmarks.

### Cost-allocation scenarios

Let V = P2_F, and calculate directional L and U from the same available hedges. For centre input C equal to P2_F or P-M ROLL,

$$B=C+(L-V)-Vc,\qquad A=C+(U-V)+Vc.$$

Changing C holds the hedge offsets and AUD cost amounts fixed. The actual raw centre is C + (L + U)/2 − V. The full-cost case includes all non-hedge charges. The **no-creation-fee scenario** removes fixed and variable creation allocations but keeps margin and basis, c = 0.0002. The hedge-only scenario sets c = 0. Neither is an estimate of all real marginal costs or a universally profitable minimum spread.

In the forward ASX full-day results with P2_F, mean rounded widths are about 14.53 bps for Q1, 9.00 for the no-creation-fee scenario and 5.00 for hedge-only, against 2.69 observed. Raw widths are approximately 12.97, 7.44 and 3.44 bps. Fee allocation matters, but removing creation charges does not explain the entire discrepancy.

### Predicting observed width

Q-M uses either the median of the previous 60 strictly available ASX full spreads or the latest strictly available spread. It places half the predicted width on each side of a P2_F or P-M centre. Q0 supplies width during rolling warm-up; no targets are dropped. The same candidate quotes are compared with both venues and each venue's own complete past bid/ask quote.

A historical width can be a whole number of ticks while the new continuous centre puts its endpoints between ticks. Rounding each side outward then adds width. In 3,864 of 3,959 common mature labels (97.60%), the current Q-M rule adds exactly one tick. Persisting a complete past quote avoids introducing that recentering expansion. The expansion follows from recentering a historical tick width around a new continuous value.

For centre and full-width errors in AUD, endpoint MSE satisfies

$$\operatorname{MSE}_B=\overline{e_c^2}+\tfrac14\overline{e_w^2}-\overline{e_ce_w},\qquad \operatorname{MSE}_A=\overline{e_c^2}+\tfrac14\overline{e_w^2}+\overline{e_ce_w}.$$

### Quote prediction results

Correcting the centre exposes the width problem. In the ASX final phase, changing Q1's centre from P2_F to P-M reduces rounded centre RMSE from 5.352 to 0.863 bps and bid RMSE from 11.391 to 6.239, but raises ask RMSE from 1.561 to 6.108. The original low centre had partly offset excessive width on the ask.

Q-M ROLL with P-M achieves bid/ask RMSE of 1.410/1.278 bps; strict complete-quote persistence achieves 0.844/0.824. Q-M spread RMSE rises from 1.088 bps before rounding to 1.996 under the outward rule, versus 0.831 for strict quote persistence. Discretisation therefore explains part of the width error, while even the raw forecast does not beat that benchmark. Some Cboe width comparisons favour rolling over last-spread forecasts, but its own complete-quote persistence remains stronger on endpoints.

Better centre fit, narrower width and better individual endpoints are distinct outcomes. Together the results explain interactions among fee allocation, market history and tick rounding, without identifying lower dealer costs or higher trading profit.


[Back to contents](#contents)


### Table 74. Forward quote errors: tick-rounded RMSE (bps)

| Venue | Centre input | Width / cost assumption | Centre RMSE (bps) | Full-spread RMSE (bps) | Bid RMSE (bps) | Ask RMSE (bps) |
| --- | --- | --- | --- | --- | --- | --- |
| ASX | Own-venue previous complete quote | Strict persistence | 0.7233652951172098 | 0.8306366663394626 | 0.8436199981938947 | 0.8244990204608301 |
| ASX | Forward P2 | Supplied hedge spreads | 5.351692212448142 | 12.239644193998512 | 11.390709171659168 | 1.561220240091206 |
| ASX | Rolling market-gap correction | Supplied hedge spreads | 0.8630585629742901 | 12.226430822416336 | 6.239205680093244 | 6.107770294911811 |
| ASX | Rolling market-gap correction | No fixed or variable creation fees | 0.8433847386394181 | 6.910321197093245 | 3.616490438325175 | 3.4956919297531273 |
| ASX | Rolling market-gap correction | Rolling observed spread | 0.90270943869886 | 1.9960973918770768 | 1.4102017124859296 | 1.2780071167497222 |
| Cboe | Own-venue previous complete quote | Strict persistence | 0.6703943842973068 | 0.9617693731556723 | 0.8564656013641162 | 0.7923535184781454 |
| Cboe | Forward P2 | Supplied hedge spreads | 5.232373604877346 | 9.371705442415696 | 9.830252581435731 | 1.42689618294691 |
| Cboe | Rolling market-gap correction | Supplied hedge spreads | 0.8606012584498641 | 9.354271555269971 | 4.7452025064783845 | 4.766080191254697 |

[Complete table: 10 rows](../results/tables/t074_forward_quote_errors_tick_rounded_rmse_bps.csv)


### Table 75. Full-day predicted width and full-spread errors (bps)

| Venue | Centre input | Width / cost assumption | Rounding | N | Mean predicted width | Mean observed width | Bias | MAE | RMSE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Forward P2 | Fixed hedge spreads | Before rounding | 4320 | 10.481596365773358 | 2.690234630568274 | 7.791361735205085 | 7.791361735205085 | 7.843060393156458 |
| ASX | Forward P2 | Fixed hedge spreads | Outward rounded | 4320 | 12.025570610106373 | 2.690234630568274 | 9.3353359795381 | 9.3353359795381 | 9.40359323376492 |
| Cboe | Forward P2 | Fixed hedge spreads | Before rounding | 4320 | 10.48148398268788 | 7.956677183988729 | 2.524806798699148 | 7.213446282320507 | 35.56292572798878 |
| Cboe | Forward P2 | Fixed hedge spreads | Outward rounded | 4320 | 12.025442666508424 | 7.956677183988729 | 4.068765482519694 | 8.742107695532749 | 35.70910933166036 |
| ASX | Forward P2 | Supplied hedge spreads | Before rounding | 4320 | 12.966696582817963 | 2.690234630568274 | 10.276461952249692 | 10.276461952249692 | 10.482889823684838 |
| ASX | Forward P2 | Supplied hedge spreads | Outward rounded | 4320 | 14.527523903380535 | 2.690234630568274 | 11.837289272812262 | 11.837289272812262 | 12.028819814999832 |
| Cboe | Forward P2 | Supplied hedge spreads | Before rounding | 4320 | 12.966555876616145 | 7.956677183988729 | 5.009878692627414 | 9.676265625890176 | 35.890502335521006 |
| Cboe | Forward P2 | Supplied hedge spreads | Outward rounded | 4320 | 14.527361410903596 | 7.956677183988729 | 6.570684226914868 | 11.222588365385944 | 36.15327884308661 |

[Complete table: 28 rows](../results/tables/t075_full_day_predicted_width_and_full_spread_errors_bps.csv)


### Table 76. ASX: raw quote errors by session

| Evaluation period | Centre input | Width / cost assumption | N | Bias · ask | Bias · bid | Bias · center | Bias · spread | MAE · ask | MAE · bid | MAE · center | MAE · spread | RMSE · ask | RMSE · bid | RMSE · center | RMSE · spread |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full day | ASX previous complete quote | Boundary persistence | 4320 | -0.0009523711540169 | -0.0026595060335686 | -0.0018059385937925 | 0.0017071348795004 | 0.339831912752575 | 0.3074433110032762 | 0.3177679041609324 | 0.3720183271705816 | 0.7664126771020182 | 0.731274207761528 | 0.6367497790275365 | 0.788986433820966 |
| Full day | ASX previous complete quote | Strict persistence | 4320 | -0.0020879795468632 | -0.0055011672092557 | -0.0037945733780595 | 0.0034131876623416 | 0.5087075742998534 | 0.4796104457789591 | 0.4818760180615775 | 0.4788890509117642 | 0.964807977221238 | 0.9433498855658132 | 0.8366924225324863 | 0.9172295455995418 |
| Full day | Own-venue previous complete quote | Boundary persistence | 4320 | -0.0009523711540169 | -0.0026595060335686 | -0.0018059385937925 | 0.0017071348795004 | 0.339831912752575 | 0.3074433110032762 | 0.3177679041609324 | 0.3720183271705816 | 0.7664126771020182 | 0.731274207761528 | 0.6367497790275365 | 0.788986433820966 |
| Full day | Own-venue previous complete quote | Strict persistence | 4320 | -0.0020879795468632 | -0.0055011672092557 | -0.0037945733780595 | 0.0034131876623416 | 0.5087075742998534 | 0.4796104457789591 | 0.4818760180615775 | 0.4788890509117642 | 0.964807977221238 | 0.9433498855658132 | 0.8366924225324863 | 0.9172295455995418 |
| Full day | Forward P2 | Fixed hedge spreads | 4320 | -1.258358045438599 | -9.049719780643684 | -5.154038913041145 | 7.791361735205085 | 1.3684316851838845 | 9.049719780643684 | 5.154038913041145 | 7.791361735205085 | 1.5772825414728409 | 9.10077614959992 | 5.222793724407084 | 7.843060393156458 |
| Full day | Rolling market-gap correction | Fixed hedge spreads | 4320 | 3.8266397304859394 | -3.964722004719129 | -0.0690411371165833 | 7.791361735205085 | 3.8363019864448353 | 3.964867064151354 | 0.6653261280814716 | 7.791361735205085 | 3.9505759264525775 | 4.090206617425861 | 0.8888312996714589 | 7.843060393156458 |
| Full day | Forward P2 | Supplied hedge spreads | 4320 | -0.0158079369162776 | -10.292269889165976 | -5.154038913041145 | 10.276461952249692 | 1.0581517625782484 | 10.292269889165976 | 5.154038913041145 | 10.276461952249692 | 1.3214339048773454 | 10.380484118682034 | 5.222793724407084 | 10.482889823684838 |
| Full day | Rolling market-gap correction | Supplied hedge spreads | 4320 | 5.069189839008246 | -5.2072721132414195 | -0.0690411371165833 | 10.276461952249692 | 5.071336464369587 | 5.2072721132414195 | 0.6653261280814716 | 10.276461952249692 | 5.240365921541549 | 5.391112751061197 | 0.8888312996714589 | 10.482889823684838 |

[Complete table: 90 rows](../results/tables/t076_asx_raw_quote_errors_by_session.csv)


### Table 77. ASX: outward-rounded quote errors by session

| Evaluation period | Centre input | Width / cost assumption | N | Bias · ask | Bias · bid | Bias · center | Bias · spread | MAE · ask | MAE · bid | MAE · center | MAE · spread | RMSE · ask | RMSE · bid | RMSE · center | RMSE · spread |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full day | ASX previous complete quote | Boundary persistence | 4320 | -0.0006992055641686 | -0.0028583226406706 | -0.0017787641024193 | 0.0021591170764508 | 0.3400850783424234 | 0.3076421276103783 | 0.3177407296695593 | 0.3724703093675319 | 0.7672587070410197 | 0.7328465386165683 | 0.6366809194393835 | 0.7937566205534902 |
| Full day | ASX previous complete quote | Strict persistence | 4320 | -0.0017643283143894 | -0.0057217757508764 | -0.0037430520326324 | 0.0039574474364359 | 0.5090312255323273 | 0.4798310543205798 | 0.4818244967161505 | 0.4794333106858586 | 0.9655825567273464 | 0.9447116392136872 | 0.8365706205446847 | 0.922094299738426 |
| Full day | Own-venue previous complete quote | Boundary persistence | 4320 | -0.0006992055641686 | -0.0028583226406706 | -0.0017787641024193 | 0.0021591170764508 | 0.3400850783424234 | 0.3076421276103783 | 0.3177407296695593 | 0.3724703093675319 | 0.7672587070410197 | 0.7328465386165683 | 0.6366809194393835 | 0.7937566205534902 |
| Full day | Own-venue previous complete quote | Strict persistence | 4320 | -0.0017643283143894 | -0.0057217757508764 | -0.0037430520326324 | 0.0039574474364359 | 0.5090312255323273 | 0.4798310543205798 | 0.4818244967161505 | 0.4794333106858586 | 0.9655825567273464 | 0.9447116392136872 | 0.8365706205446847 | 0.922094299738426 |
| Full day | Forward P2 | Fixed hedge spreads | 4320 | -0.4876784530547067 | -9.823014432592782 | -5.1553464428238 | 9.3353359795381 | 0.7779866657851593 | 9.823014432592782 | 5.1553464428238 | 9.3353359795381 | 1.1505369346436165 | 9.879397951348382 | 5.2303181674747306 | 9.40359323376492 |
| Full day | Rolling market-gap correction | Fixed hedge spreads | 4320 | 4.611755703738488 | -4.741593694078221 | -0.0649189951698209 | 9.353349397816684 | 4.613914598404716 | 4.741593694078221 | 0.6470359681031326 | 9.353349397816684 | 4.7378126116072625 | 4.867715068181179 | 0.9407892568743365 | 9.420334333345336 |
| Full day | Forward P2 | Supplied hedge spreads | 4320 | 0.7577151298129786 | -11.079574142999258 | -5.160929506593206 | 11.837289272812262 | 1.102097915422388 | 11.079574142999258 | 5.160929506593206 | 11.837289272812262 | 1.5875804948308672 | 11.171024277939445 | 5.242420346319794 | 12.028819814999832 |
| Full day | Rolling market-gap correction | Supplied hedge spreads | 4320 | 5.832682657640472 | -6.005333328555764 | -0.0863253354575388 | 11.838015986196188 | 5.832682657640472 | 6.005333328555764 | 0.6861214934542211 | 11.838015986196188 | 5.995316127186018 | 6.18266042436294 | 0.9518359522162798 | 12.029723357419067 |

[Complete table: 90 rows](../results/tables/t077_asx_outward_rounded_quote_errors_by_session.csv)


### Table 78. Cboe: raw quote errors by session

| Evaluation period | Centre input | Width / cost assumption | N | Bias · ask | Bias · bid | Bias · center | Bias · spread | MAE · ask | MAE · bid | MAE · center | MAE · spread | RMSE · ask | RMSE · bid | RMSE · center | RMSE · spread |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full day | ASX previous complete quote | Boundary persistence | 4320 | -2.7412900530072255 | 2.523450437196941 | -0.1089198079051194 | -5.2647404902042165 | 2.773004404273551 | 2.5515337973686725 | 0.982476097363042 | 5.275548298183466 | 21.257755885148292 | 16.598166717936017 | 6.533847071974945 | 35.83319713754395 |
| Full day | ASX previous complete quote | Strict persistence | 4320 | -2.7424273743309344 | 2.520612209142609 | -0.11090758259414 | -5.263039583473594 | 2.809459524688281 | 2.5818232782606763 | 1.0835549190813776 | 5.274564311731938 | 21.259514822580655 | 16.57968164937485 | 6.557602993478317 | 35.80079608181896 |
| Full day | Own-venue previous complete quote | Boundary persistence | 4320 | -0.0009741645566264 | -0.0009001519437037 | -0.0009371582501645 | -7.401261299421444e-05 | 0.5159277707167916 | 0.5285846587583185 | 0.4396438298478226 | 0.7829117006379247 | 6.618109726157691 | 6.538687288862477 | 3.25372095066161 | 11.435069545870403 |
| Full day | Own-venue previous complete quote | Strict persistence | 4320 | -0.0021211544429297 | -0.0023543812322368 | -0.002237767837583 | 0.0002332267892354 | 0.815173585258926 | 0.8620559458734746 | 0.6800637196489977 | 1.1807237771241448 | 9.359878473909966 | 9.21485249374506 | 4.587432580550476 | 16.151269681709305 |
| Full day | Forward P2 | Fixed hedge spreads | 4320 | -3.998799688766826 | -6.523606487465974 | -5.261203088116382 | 2.524806798699148 | 4.001691366421532 | 8.298673625535132 | 5.261203088116382 | 7.213446282320507 | 21.24905284181524 | 17.830113288924707 | 8.278717998667561 | 35.56292572798878 |
| Full day | Rolling market-gap correction | Fixed hedge spreads | 4320 | 1.086298703394987 | -1.438508095304146 | -0.1761046959545453 | 2.524806798699148 | 4.071232070016886 | 3.2184679535466154 | 0.9867371142383438 | 7.213446282320507 | 21.258449356101835 | 16.387830865517405 | 6.637839495480838 | 35.56292572798878 |
| Full day | Forward P2 | Supplied hedge spreads | 4320 | -2.7562637418026745 | -7.7661424344300976 | -5.261203088116382 | 5.009878692627414 | 3.0032421843685095 | 9.534779741421245 | 5.261203088116382 | 9.676265625890176 | 21.07760167015715 | 18.35410390580623 | 8.278717998667561 | 35.890502335521006 |
| Full day | Rolling market-gap correction | Supplied hedge spreads | 4320 | 2.328834650359124 | -2.6810440422682658 | -0.1761046959545453 | 5.009878692627414 | 5.278896968634975 | 4.450560372290329 | 0.9867371142383438 | 9.676265625890176 | 21.383667374122084 | 16.58085265951228 | 6.637839495480838 | 35.890502335521006 |

[Complete table: 90 rows](../results/tables/t078_cboe_raw_quote_errors_by_session.csv)


### Table 79. Cboe: outward-rounded quote errors by session

| Evaluation period | Centre input | Width / cost assumption | N | Bias · ask | Bias · bid | Bias · center | Bias · spread | MAE · ask | MAE · bid | MAE · center | MAE · spread | RMSE · ask | RMSE · bid | RMSE · center | RMSE · spread |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full day | ASX previous complete quote | Boundary persistence | 4320 | -2.7410369267715806 | 2.523251651495576 | -0.1088926376379794 | -5.264288578267208 | 2.7727512780379056 | 2.5513350116673075 | 0.9824489270959018 | 5.275096386246456 | 21.254028539854332 | 16.594493605190223 | 6.533833899616168 | 35.825381402857225 |
| Full day | ASX previous complete quote | Strict persistence | 4320 | -2.7421037843630285 | 2.5203916382807177 | -0.1108560730411319 | -5.262495422643797 | 2.809135934720375 | 2.5816027073987855 | 1.0835034095283695 | 5.274020150902141 | 21.254741323490663 | 16.575604008968305 | 6.557569483013884 | 35.79137443411521 |
| Full day | Own-venue previous complete quote | Boundary persistence | 4320 | -0.0007210383209814 | -0.0010989376450686 | -0.0009099879830245 | 0.0003778993240156 | 0.5156746444811466 | 0.5283858730569536 | 0.4396166595806826 | 0.7824597887009148 | 6.606127477414332 | 6.529357631331897 | 3.253694498964545 | 11.41055437220266 |
| Full day | Own-venue previous complete quote | Strict persistence | 4320 | -0.0017975644750237 | -0.0025749520941277 | -0.0021862582845749 | 0.0007773876190321 | 0.81484999529102 | 0.8618353750115837 | 0.6800122100959898 | 1.180179616294348 | 9.34903114142521 | 9.207513841911318 | 4.587384678177228 | 16.13037495293752 |
| Full day | Forward P2 | Fixed hedge spreads | 4320 | -3.2281287959949374 | -7.29689427851461 | -5.262511537254806 | 4.068765482519694 | 3.235337026652278 | 9.067767132153431 | 5.262511537254806 | 8.742107695532749 | 21.11541377707427 | 18.135742309796388 | 8.282378990186364 | 35.70910933166036 |
| Full day | Rolling market-gap correction | Fixed hedge spreads | 4320 | 1.87140499570566 | -2.2153725329720144 | -0.1719837686331091 | 4.086777528677651 | 4.831736124939986 | 3.9869665127213687 | 0.9579941807089164 | 8.760119741690705 | 21.31259326292681 | 16.48450186155306 | 6.643195938554205 | 35.71278002784027 |
| Full day | Forward P2 | Supplied hedge spreads | 4320 | -1.98275278039394 | -8.553437007308784 | -5.268094893851404 | 6.570684226914868 | 2.535939935095281 | 10.316394622278857 | 5.268094893851404 | 11.222588365385944 | 21.007701368238756 | 18.6987602067377 | 8.289673229180691 | 36.15327884308661 |
| Full day | Rolling market-gap correction | Supplied hedge spreads | 4320 | 3.092315163693771 | -3.479096615763277 | -0.1933907260346228 | 6.571411779456998 | 6.0253747602782655 | 5.242054230733349 | 0.9999643967096412 | 11.223315917928074 | 21.494630932081513 | 16.726565008990114 | 6.643839142227246 | 36.15289584005087 |

[Complete table: 90 rows](../results/tables/t079_cboe_outward_rounded_quote_errors_by_session.csv)


![Figure 12](../figures/figure_12.png)


### Table 80. ASX centre/width decomposition of endpoint errors

| Venue | Centre input | Width / cost assumption | Rounding | Evaluation period | Unit | N | Centre MSE | One-quarter width MSE | Mean centre × width error | Bid MSE from identity | Ask MSE from identity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ASX | Forward P2 | Supplied hedge spreads | Outward rounded | 14:00–16:00 evaluation | (AUD per unit)² | 1440 | 0.0011851215277778 | 0.0015497048611111 | -0.0026339930555556 | 0.0053688194444445 | 0.0001008333333333 |
| ASX | Rolling market-gap correction | Supplied hedge spreads | Outward rounded | 14:00–16:00 evaluation | (AUD per unit)² | 1440 | 3.0815972222222124e-05 | 0.0015463715277777 | -3.364583333332495e-05 | 0.0016108333333333 | 0.0015435416666666 |
| ASX | Rolling market-gap correction | Rolling observed spread | Outward rounded | 14:00–16:00 evaluation | (AUD per unit)² | 1440 | 3.371527777777438e-05 | 4.121527777777776e-05 | -7.361111111105896e-06 | 8.229166666665804e-05 | 6.756944444444624e-05 |

[Complete table: 3 rows](../results/tables/t080_asx_centre_width_decomposition_of_endpoint_errors.csv)


### Table 81. Q-M outward-rounding effect: ASX common mature sample, 3,959 targets

| Measure | Value | Unit |
| --- | --- | --- |
| Common mature observations | 3959.0 | five-second intervals |
| Outward rounding adds exactly one tick | 3864.0 | five-second intervals |
| Share with exactly one additional tick | 97.60040414246022 | % of common mature sample |

[Complete table: 3 rows](../results/tables/t081_q_m_outward_rounding_effect_asx_common_mature_sample_3_959_targets.csv)


### Table 82. Q-M spread errors: ASX final 14:00–16:00, 1,440 targets; raw, outward-rounded and strict persistence

| Quote method | N | Bid RMSE (bps) | Ask RMSE (bps) | Spread RMSE (bps) |
| --- | --- | --- | --- | --- |
| Q-M: unrounded | 1440 | 1.0144901035277862 | 0.9137721593155917 | 1.0882275508556838 |
| Q-M: existing outward grid | 1440 | 1.4102017124859294 | 1.2780071167497222 | 1.9960973918770468 |
| Strict own-market quote persistence | 1440 | 0.8436199981938947 | 0.8244990204608301 | 0.8306366663395109 |

[Complete table: 3 rows](../results/tables/t082_q_m_spread_errors_asx_final_14_00_16_00_1_440_targets_raw_outward_rounded_and_strict_persistenc.csv)


<a id="section-12"></a>

<a id="chapter-12"></a>
## 12. Learning Experiments and Model Complexity

### What can be learned from the available targets?

Future market midpoints and spreads are observable prediction targets. True independent NAV and dealer execution costs are not. A flexible model cannot bridge that distinction merely by fitting the quotes well. Current bid and ask must also not be used to predict their own midpoint as if they were prior information.

The intraday sample covers one trading day and contains serially dependent observations. Chronological evaluation is useful, but offers limited evidence for further tuning or generalisation. Two experiments address narrow questions: a regression tests lagged NQ pressure beyond recent price movement, and K-means describes quote-state groupings.

### 12.1 Lagged NQ order-book pressure

Pressure combines half-spread and displayed size imbalance:

$$z_{l-5}=\frac{A_{l-5}-B_{l-5}}{2} \frac{Q_{B,l-5}-Q_{A,l-5}}{Q_{B,l-5}+Q_{A,l-5}}.$$

It equals microprice minus midpoint and has NQ index-point units. The autoregressive control predicts the next midpoint change from the latest known change, with an intercept. The augmented regression adds pressure from the preceding bar. In words, the equations are **next change = intercept + slope × latest change + error**, and the same equation **plus pressure coefficient × lagged pressure**.

For an origin labelled l, the latest change spans l − 5 to l, observed at l + 5; pressure is from l − 5; the next change spans l to l + 5 and becomes available at l + 10. This asks whether older pressure adds information beyond the latest price change. It does not test every available order-book feature. Zero change, the training mean and unscaled pressure transfer are additional controls.



[Back to contents](#contents)


### Table 83. Nasdaq futures-change prediction: holdout errors

| Model | N | Bias (NQ points) | MAE (NQ points) | RMSE (NQ points) | Three-class sign accuracy |
| --- | --- | --- | --- | --- | --- |
| Zero change | 1438 | -0.0292941585535465 | 0.8564847009735744 | 1.1972211174354468 | 0.0702364394993045 |
| Training mean | 1438 | -0.0119644156765486 | 0.8578826496340276 | 1.1969224718211704 | 0.4596662030598052 |
| Autoregressive control | 1438 | -0.0115038758437416 | 0.8581009756043501 | 1.1960688923507752 | 0.4631432545201669 |
| Autoregression + lagged pressure | 1438 | -0.0124252367550277 | 0.858123537145803 | 1.1962743620690657 | 0.4652294853963838 |
| Unscaled pressure transfer | 1438 | -0.0143636406284181 | 0.8625284548745954 | 1.1988221619351924 | 0.2614742698191933 |

[Complete table: 5 rows](../results/tables/t083_nasdaq_futures_change_prediction_holdout_errors.csv)


### Table 84. Pressure comparisons by period

| Evaluation period | N | Pressure minus AR MSE (index points²) | Pressure minus zero MSE (index points²) |
| --- | --- | --- | --- |
| train | 2878 | -3.880705802972173e-05 | -0.0036211625393893 |
| holdout | 1438 | 0.0004915540945391 | -0.0022660546896302 |
| 14:00-15:00 | 720 | 0.0014360377605422 | -0.0016859817823406 |
| 15:00-15:30 | 360 | -0.000734821610081 | -0.0033754669083815 |
| 15:30-16:00 | 358 | -0.0001747391620505 | -0.0023170717133682 |

[Complete table: 5 rows](../results/tables/t084_pressure_comparisons_by_period.csv)


![Figure 13](../figures/figure_13.png)


Training covers 10:00–14:00 and holdout 14:00–16:00. Boundary exclusions leave 2,878 training and 1,438 holdout targets. RMSE is 1.196069 NQ points for the autoregressive control and 1.196274 with pressure. The difference is very small and favours the control. Pressure improves RMSE in two of three subperiods but slightly worsens full-holdout NQ-change RMSE. This result provides no evidence for adding this signal to the ETF quoting model; its effect on ETF quote forecasts was not tested directly.

Three-class directional accuracy means exact agreement with negative, zero or positive changes. Here the positive training-mean forecast also predicts the training-majority sign (up); its holdout accuracy is 45.97%, versus 46.52% with pressure. This is the relevant simple comparison, rather than a forecast that always predicts zero. The differences have not been tested for statistical significance, so this experiment provides limited evidence about the broader predictive value of order-book information.



### 12.2 K-means as description

The eight features are each venue's spread in ticks, displayed depth and imbalance, plus strictly historical NQ and FX volatility. Spread and depth use log(1 + x) to compress scale while preserving zero. Volatility is the sample standard deviation of 60 simple returns from 61 prices. Training medians and interquartile ranges scale the features so that units alone do not dominate distance. No iNAV, residual, midpoint gap or time-of-day label enters the clustering.

K = 3 is fitted on 2,880 labels from 10:00–14:00 and applied to the final 1,440 labels. The main run uses seed 3666 and 20 initialisations. On scaled vectors zᵢ it minimises

$$\min_{\mu_1,\mu_2,\mu_3}\sum_{i\in\mathrm{train}}\min_{k\in\{1,2,3\}}\|z_i-\mu_k\|_2^2.$$



### Table 85. Three descriptive groups: training and evaluation occupancy

| Cluster | Full-day N | Training N (10:00–14:00) | Evaluation N (14:00–16:00) |
| --- | --- | --- | --- |
| 0 | 737 | 466 | 271 |
| 1 | 3562 | 2393 | 1169 |
| 2 | 21 | 21 | 0 |

[Complete table: 3 rows](../results/tables/t085_three_descriptive_groups_training_and_evaluation_occupancy.csv)


### Table 86. Cluster membership by opening and session intervals

| Cluster | Full-day N | N in first 21 intervals | N in first 24 intervals | Training N (10:00–14:00) | Evaluation N (14:00–16:00) | Opening N | Mid-session N | Closing N |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 737 | 0 | 3 | 466 | 271 | 88 | 578 | 71 |
| 1 | 3562 | 0 | 0 | 2393 | 1169 | 251 | 3022 | 289 |
| 2 | 21 | 21 | 21 | 21 | 0 | 21 | 0 | 0 |

[Complete table: 3 rows](../results/tables/t086_cluster_membership_by_opening_and_session_intervals.csv)


### Table 87. Alternative feature and seed partitions

| Comparison | Period | N | Adjusted rand index | Normalized mutual information | Main-to-comparator purity | Comparator-to-main purity |
| --- | --- | --- | --- | --- | --- | --- |
| Alternative seed 3667 | Full day | 4320 | 1.0 | 1.0 | 1.0 | 1.0 |
| Alternative seed 3668 | Full day | 4320 | 1.0 | 1.0 | 1.0 | 1.0 |
| Six ETF quote features, excluding hedge volatility | Full day | 4320 | 0.9977664913730389 | 0.9926727730782852 | 0.999537037037037 | 0.999537037037037 |
| ASX and Cboe spreads only | Full day | 4320 | 0.0040548042500506 | 0.0543737109094104 | 0.6388888888888888 | 0.829398148148148 |

[Complete table: 4 rows](../results/tables/t087_alternative_feature_and_seed_partitions.csv)


### Table 88. Agreement with observable market-state rules

| Comparison | Period | N | Adjusted rand index | Normalized mutual information | Main-to-comparator purity | Comparator-to-main purity |
| --- | --- | --- | --- | --- | --- | --- |
| Session periods | Full day | 4320 | 0.0658422979122113 | 0.0278678176263339 | 0.8381944444444444 | 0.824537037037037 |
| Session periods | Evaluation period, 14:00–16:00 | 1440 | 0.0059756923578484 | 0.0001686602700615 | 0.75 | 0.8118055555555554 |
| ASX spread groups | Full day | 4320 | -0.0758118693442433 | 0.0371281051176573 | 0.9319444444444444 | 0.824537037037037 |
| ASX spread groups | Evaluation period, 14:00–16:00 | 1440 | -0.0668283154391996 | 0.0356245551791257 | 0.9416666666666667 | 0.8118055555555554 |
| Cboe spread groups | Full day | 4320 | 0.0036501373547376 | 0.0312682948698308 | 0.61875 | 0.824537037037037 |
| Cboe spread groups | Evaluation period, 14:00–16:00 | 1440 | -0.0117154852948997 | 0.0035248498750442 | 0.5944444444444444 | 0.8118055555555554 |
| ASX displayed-depth groups | Full day | 4320 | 0.1335951485389639 | 0.2900897156511185 | 0.5078703703703704 | 0.8319444444444444 |
| ASX displayed-depth groups | Evaluation period, 14:00–16:00 | 1440 | 0.1469131944135891 | 0.3073656849922092 | 0.5194444444444444 | 0.8395833333333333 |

[Complete table: 10 rows](../results/tables/t088_agreement_with_observable_market_state_rules.csv)


### Table 89. Cboe P2 errors conditional on observed market states

| Grouping variable | State / interval | N | Bias (bps) | MAE (bps) | RMSE (bps) | Share of full-day SSE |
| --- | --- | --- | --- | --- | --- | --- |
| Session periods | 15:30–16:00 | 360 | -5.366199790266921 | 5.366199790266921 | 5.405344702483512 | 0.0355817146703301 |
| Session periods | 10:30–15:30 | 3600 | -4.982538389142343 | 4.982538389142343 | 5.021001024214014 | 0.3070157841756319 |
| Session periods | 10:00–10:30 | 360 | -7.938551557703834 | 7.938551557703834 | 23.2340882220863 | 0.6574025011540378 |
| Cboe spread groups | Group 1 | 1560 | -5.128251952196552 | 5.128251952196552 | 5.177766381885647 | 0.1414774046640998 |
| Cboe spread groups | Group 2 | 2652 | -4.9070493206265535 | 4.9070493206265535 | 4.942482250157803 | 0.2191499316283329 |
| Cboe spread groups | Group 3 | 108 | -15.863711504200584 | 15.863711504200584 | 41.83370819818424 | 0.6393726637075671 |
| Cboe displayed-depth groups | Group 1 | 1514 | -6.0433096465887175 | 6.0433096465887175 | 12.299946580452335 | 0.7748362111970741 |
| Cboe displayed-depth groups | Group 2 | 1449 | -4.913773282861059 | 4.913773282861059 | 4.955682231770257 | 0.1203795928579422 |

[Complete table: 9 rows](../results/tables/t089_cboe_p2_errors_conditional_on_observed_market_states.csv)


![Figure 14](../figures/figure_14.png)


Transfer observations use the nearest fitted centre without refitting the scaler or centres. Full-day cluster counts are 737, 3,562 and 21. The small group identifies extreme Cboe opening quotes already visible in the venue analysis and contains 63.21% of full-day Cboe bps-squared error. It is distinct from the first-24-label diagnostic and does not justify deleting observations.

Seed variants have adjusted Rand index (ARI) of 1; excluding hedge volatility gives ARI about 0.998. Training separately on the first and second two-hour blocks gives transfer ARI only about 0.386. ARI measures agreement between partitions after ignoring arbitrary cluster names. Initialisation stability, time stability and economic usefulness are separate properties. The groups cannot be identified as private inventory or informed-trading regimes from these features.


Supplementary agreement measures: normalized mutual information measures shared partition information (0 to 1); each directional purity assigns every group to its most frequent group in the other partition. They describe partition correspondence, not forecast accuracy. Rule groups use the training-period one-third and two-thirds quantiles, with repeated thresholds removed and equality assigned to the lower group. ASX spread therefore has two groups (≤2 ticks, >2 ticks); Cboe spread thresholds are 3 and 4 ticks. ASX depth thresholds are 22,479 and 41,146 units; Cboe depth thresholds are 39,610 and 64,158 units. These fixed thresholds are applied to later observations; tied values mean groups need not contain equal counts.
### 12.3 Implications for more flexible methods

Ridge, Lasso and nonlinear predictors could model future quotes; Gaussian mixtures, hidden Markov models and PCA could add grouping or state assumptions. None was implemented here. Additional flexibility would require stronger validation across days, while independent NAV and dealer-cost labels would still be missing. The completed pressure regression and K-means experiment support limited predictive and descriptive conclusions rather than a more complex main quoting model.


<a id="section-13"></a>

<a id="chapter-13"></a>
## 13. Research Synthesis and Economic Interpretation

### What the results establish

P2 is the main independent-value specification because it updates the stock basket with futures and converts stocks and accruals at current FX without applying the equity return to cash. Whole-NAV scaling (T) gives almost identical results. Joint futures and FX information substantially improves agreement with observed prices, but a persistent negative level difference remains. The data cannot assign it uniquely to basket references, proxy tracking or an ETF market premium.

Q0 is a transparent full-cost quoting benchmark, not an estimated optimal strategy. Its rounded ASX spread is about 12.03 bps, compared with 2.69 observed. Q1 widens this to about 14.53 bps, mainly because the supplied indicative FX spread exceeds the fixed Q0 assumption. Cash separation and the directional interval centre have very small effects; fee allocation and rounding matter more for these quotes.

Historical beta is close to one, but its slight holdout RMSE benefit is concentrated in one interval and does not extend to MAE. The fitted beta's small intraday effect is a point-estimate result, not a bound on parameter uncertainty. P-M and Q-M use informative past quotes, yet do not consistently beat simple persistence. Pressure does not reduce full-holdout NQ-change RMSE, and clustering describes the opening without establishing stable economic regimes.

### Why real quotes may differ from the cost model

| Mechanism | Possible effect on quotes |
|:---|:---|
| Opposing customer flows and inventory netting | Reduce the net quantity requiring a new creation or hedge |
| Secondary-market replenishment | Allow ETF inventory to be obtained without an immediate primary-market creation |
| Aggregated hedging and execution terms | Make per-fill costs differ from a full immediate NQ and indicative-FX spread |
| Competition among liquidity suppliers | Limit the margin that can be charged at displayed prices |
| Inventory imbalance | Shift the quote centre to encourage inventory-reducing trades |
| Unhedged volatility and adverse selection | Increase compensation for price risk and widen spreads |

For example, a long inventory position may encourage a dealer to lower both quotes to sell stock and discourage further purchases. Greater uncertainty about the next price or informed order flow may instead widen the risk allowance. Displayed depth is not private inventory, and the available data cannot estimate these mechanisms' contributions. They explain why allocating every creation and immediate hedge charge to both sides can overstate per-fill costs, without establishing a unique actual-cost model.

### Scope of each conclusion

| Analysis | Supported interpretation |
|:---|:---|
| T and P2 | Independent indicative-value proxies with a persistent market-level difference |
| Q0, Q1 and Q-E | Transparent cost assumptions and fee-allocation sensitivities |
| Historical beta and P-D/Q-D | Conditional exposure and hedge-side diagnostics |
| P-M and Q-M | Market-quote forecasts assessed against matched persistence controls |
| NQ pressure and K-means | A limited predictor test and descriptive intraday grouping |

Further refinements produced mixed or negligible benefits. The most useful next evidence would be verified reference and futures-series conventions, additional days evaluated under unchanged rules, and execution, inventory and fee data. The current results support this day's model comparisons and microstructure description; they do not establish cross-day accuracy, executable arbitrage or market-making profit.


[Back to contents](#contents)


<a id="section-14"></a>
<a id="chapter-14"></a>
## 14. Reproducibility and Source Access

This is a saved-results reading edition. The numbered aggregate tables throughout the analysis are published as plain CSV files in `results/tables/`, with complete-table links beside the displayed excerpts; the companion notebook loads those CSV files. Every figure is a separate PNG in `figures/`. The public edition retains the scientific results, with presentation labels edited for clarity. Selected dated quote examples and intraday plots remain in the analysis. Original full quote extracts, constituent-level holdings and worksheet-cell exports are excluded; see the [data guide](../docs/DATA.md) for the distribution scope.

The repository's core calculation code covers input validation, alignment, indicative valuation, cost decomposition, outward tick rounding and error evaluation. Its documented command requires locally supplied source inputs. A separate forward-calculation command covers prediction comparisons. An [aggregate-diagnostic command](../docs/DIAGNOSTICS.md) rebuilds the baseline microstructure, input/cost sensitivities, quote-error identities and paired-venue/opening summaries. Pure historical calendar-admission helpers and statistical/learning APIs are also exported, with their input and execution scope described in the [reproduction guide](../docs/REPRODUCIBILITY.md). Displaying the saved historical, directional, forecasting and learning results is not a fresh fit or a claim that the core command regenerates every extension.

The original empirical calculation used Python 3.12, NumPy 2.3.5 and pandas 2.2.3. A successful reading-notebook run confirms that published tables and figures can be opened; it does not independently verify original source data or the economics of the models. Raw market files and the reference workbook are not redistributed here.

External source references are retained where they support timestamp, summary-bar and indicative-FX interpretation in Sections 2 and 6. The stated assumptions, negative findings, conditional historical evaluations and single-day limitations remain part of the result.

[Back to contents](#contents)

