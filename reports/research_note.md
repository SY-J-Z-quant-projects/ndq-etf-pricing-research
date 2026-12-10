# NDQ ETF Valuation and Quote Diagnostics — Research Note

## Research question and sample

How should an Australian ETF tracking US equities be valued while the regular US equity market is closed, and what explains the difference between a cost-based quote and the observed market? This study separates contemporaneous valuation, two-sided quote construction and forward market-price prediction.

The primary sample is NDQ on ASX, with Cboe Australia as a second venue, on 9 October 2026. Each venue contributes 4,320 common five-second labels from 10:00 inclusive to 16:00 exclusive, Australia/Sydney. Timestamps are converted to UTC for processing. Positive, non-crossed bid/ask pairs define valid midpoints; missing trades do not invalidate quotes. Valid opening extremes remain in the sample. Matching is exact, with no interpolation or forward filling.

Closing quotes are assumed available five seconds after their interval labels. This convention supports an internally consistent information clock; it does not verify the supplier's bar semantics or simultaneous executability. A separate one-bar hedge-lag scenario tests sensitivity to a more conservative alignment.

## Valuation

Let S₀ denote the reference USD equity basket, C₀ its cash balance, D the creation-unit size, F futures prices, and X the exchange rate in USD per AUD. The main estimate is

$$V_t=\frac{S_0(F_t/F_0)+C_0}{D X_t}.$$

Futures update the equity component while cash remains unchanged. Dividing by X converts USD assets to AUD: AUD appreciation reduces the AUD value of an unchanged USD basket.

| Estimate | ASX midpoint RMSE, bps |
| --- | ---: |
| Static reference value | 22.042 |
| Futures update only | 11.887 |
| Futures and FX update | 5.219 |
| Whole-NAV futures-scaling benchmark | 5.218 |

All four estimates use the same observations and reference scenario. Separating cash is economically explicit, but cash is small and does not improve empirical fit materially. The main model has average signed error of −5.154 bps; squared bias accounts for 97.51% of its MSE. This decomposition shows a level discrepancy rather than identifying its economic cause. Market-midpoint fit is not a direct test of true NAV accuracy.

Alternative reference scenarios increase the main model's RMSE to 7.378 and 10.147 bps, compared with 5.223 under the one-bar hedge lag. In these tests, establishing a consistent reference anchor matters more than the small timing perturbation. References should not be selected retrospectively for the best target-day fit.

## Two-sided quotes and error cancellation

Quotes combine creation fees, hedge half-spreads, margin and basis allowances around the valuation. Bids round down and asks round up to A$0.01.

| Quote | Unrounded mean full spread, bps | Rounded or observed mean full spread, bps |
| --- | ---: | ---: |
| Fixed hedge inputs | 10.482 | 12.026 |
| Supplied hedge spreads | 12.967 | 14.527 |
| ASX market | — | 2.690 |

These inputs define cost scenarios, not verified marginal costs for a dealer. AUD= is an indicative contributor FX feed. Removing fixed creation fees still leaves the fixed-input rounded spread 7.34 bps wider than ASX; fixed-fee allocation alone cannot reconcile the discrepancy.

Write the bid and ask as B=C−W/2 and A=C+W/2, where C is the quote centre and W its full width. Against a common market reference,

$$e_B=e_C-e_W/2,\qquad e_A=e_C+e_W/2.$$

A negative centre error and positive width error reinforce each other at the bid and offset at the ask. In the 14:00–16:00 controlled comparison, keeping the cost model while replacing the centre with a rolling market-informed correction reduces bid RMSE from 11.391 to 6.239 bps but increases ask RMSE from 1.561 to 6.108 bps. A close ask can therefore be a consequence of compensating errors.

## Forward prediction and stronger baselines

The prediction task uses the next revealed market midpoint, five seconds after the decision under the assumed clock. A rolling correction adds the median of 60 contiguous, strictly historical market–model gaps to the structural estimate. The strict persistence baseline uses the same earlier market information. A separate boundary baseline uses the newest midpoint assumed available exactly at the decision boundary.

| ASX predictor, 14:00–16:00 | Midpoint RMSE, bps |
| --- | ---: |
| Forward structural valuation | 5.314 |
| Rolling gap correction | 0.798 |
| Strict midpoint persistence | 0.723 |
| Boundary midpoint persistence | 0.550 |

The comparison uses 1,440 common targets. Rolling correction closes much of the structural level gap, but does not outperform persistence. The outcome supports a narrower conclusion: previous market prices are informative about the next market price; this experiment does not establish incremental predictive value from the added correction.

Historical-beta checks likewise do not justify replacing the one-for-one baseline: the small RMSE improvement is concentrated in one return interval while MAE worsens. A futures pressure signal fails to improve its autoregressive benchmark. Descriptive clustering is numerically stable across seeds but less stable across training periods. These extensions remain diagnostic results.

## Additional diagnostics

| Diagnostic | Finding | Consequence |
| --- | --- | --- |
| Cross-venue microstructure | Cboe has greater median combined top-of-book depth (56,498 versus 26,175 units) but a wider mean spread (7.957 versus 2.690 bps). Its first 24 observations account for 63.26% of full-day squared valuation error. | Depth at different prices is not directly comparable executable liquidity. Opening observations can dominate full-day comparisons. |
| Directional hedge mapping | Applying futures bid with FX ask to the lower valuation bound, and futures ask with FX bid to the upper bound, shifts the centre by at most A$0.000012496. Four quote labels cross a tick boundary. | Correct side selection and avoiding double-counted hedge spreads matter for construction, but this refinement provides little empirical gain here. |
| Tick effects | Recentring a historical tick-sized spread around a continuous corrected centre widens 3,864 of 3,959 mature observations by another tick after outward rounding. | A continuous-width improvement need not survive valid quote discretisation. Evaluation must follow rounding. |
| Historical beta | An OLS estimate of 0.997117 has an HAC interval containing one. Subsequent-sample RMSE improves slightly while MAE worsens; one interval explains more than the total net squared-error improvement. | The result does not support an unrestricted upgrade from unit beta to a fitted daily proxy. |
| Added complexity | NQ pressure raises prediction RMSE from 1.196069 to 1.196274 index points. K-means seed agreement is perfect, but agreement after changing the training period falls to about 0.386. | No pressure-based quote upgrade is adopted, and clusters are interpreted descriptively rather than as persistent regimes. |

## Limits and next evidence

The observations cover one day and are serially dependent. The later session had been inspected in earlier research, so the chronological comparison is not a new blind test. Data adjustment, futures-roll and precise source-availability conventions are not fully verified. Indicative hedge prices, absent execution and inventory records, and unknown actual fee allocation prevent conclusions about attainable trading profit.

A stronger follow-up would verify source timing and data definitions, freeze the modelling rules, and evaluate them on later untouched sessions. An execution study would additionally require firm hedge prices, fills, inventory and fee records. Those steps are outside the present results.

## Data references

The interpretation of supplied fields follows LSEG's documentation on [summary quote states](https://community.developers.lseg.com/discussion/95336/avoiding-empty-rows-during-rth-extraction), [timestamp and GMT-offset fields](https://community.developers.lseg.com/discussion/133234/what-to-do-with-the-gmt-offset-value-in-the-tickhistoryrequest-in-tick-history), and [indicative versus executable FX feeds](https://developers.lseg.com/en/article-catalog/article/Comparative-analysis-of-LSEG-FX-tick-datafeeds-during-periods-of-high-market-volatility). These references explain data semantics and do not grant redistribution rights for the supplied extracts.
