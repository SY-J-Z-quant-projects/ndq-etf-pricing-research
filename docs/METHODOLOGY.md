# Model specification and information clock

This document specifies the core formulas referenced by `models.formulas_authority` in [research_parameters.json](../config/research_parameters.json). The [full analysis](../reports/full_analysis.md) reports the comparisons and limitations; the [data guide](DATA.md) describes input provenance and validation. Parameters apply to the 9 October 2026 research session.

## Quantities and units

| Symbol | Definition | Configuration or input |
| --- | --- | --- |
| S₀ | Reference stock basket value, USD | `basket.S0_usd` = 8,931,795.610457448 |
| C₀ | Cash/accrual adjustment, USD | `basket.C0_usd` = 235 |
| D | ETF units per creation basket | `basket.D_etf_units` = 200,000 |
| F₀, X₀ | Valuation references, index points and USD per AUD | `pricing_reference.scenarios` |
| Fₜ, Xₜ | Validated futures and FX midpoints at the selected information time | Local quote inputs |
| K(E), F(E), X(E) | Fixed cost references, AUD per basket, index points and USD per AUD | `cost_reference.K_E_aud`, `F_E_points`, `X_E_usd_per_aud` |
| Vₜ, Bₜ, Aₜ | Model value, bid and ask, AUD per ETF unit | Calculation outputs |
| Mₜ | Observed venue midpoint, AUD per ETF unit | (bid + ask) / 2 |

The basket contains 101 securities. D denotes the units in that basket, not total fund units outstanding. C₀ can be a signed accrual in the calculation interface. Dividing USD by USD per AUD converts to AUD.

## Indicative valuation

The scalar implementation is [calculate_values](../src/pricing/values.py). It accepts basket and hedge inputs without accepting an NDQ market quote. The main specification retains unit futures sensitivity.

| Model | Formula | Economic treatment |
| --- | --- | --- |
| Whole-NAV scaling (T) | (S₀ + C₀)(Fₜ / F₀) / (D Xₜ) | Apply the futures return to stocks and cash, then update FX |
| P0 | (S₀ + C₀) / (D X₀) | Static reference value |
| P1 | [S₀(Fₜ / F₀) + C₀] / (D X₀) | Update stocks with futures; hold FX fixed |
| P2 | [S₀(Fₜ / F₀) + C₀] / (D Xₜ) | Update stocks and FX; keep cash separate from the equity return |

P2 is the primary indicative-value specification. The exact cash-treatment difference is

$$T_t-P2_t=\frac{C_0}{D X_t}\left(\frac{F_t}{F_0}-1\right).$$

R0 uses F₀ = 30,969.5 and X₀ = 0.69625. R1 and R2 use the explicitly timestamped alternatives in the parameter file. Source observations for R1/R2 must match the configured values. R0 does not establish synchronous reference marks for every basket asset. For fixed S₀, C₀ and D, P2 does not depend on X₀; its reference-scenario differences arise from F₀.

## Cost rates and quotes

[calculate_costs and make_quotes](../src/spread/core.py) implement Q0/Q1 and exact outward tick rounding. Cost references remain fixed when the valuation reference changes. Their configuration gives K(E) = 12,828,769.278933497 AUD, F(E) = 30,969.5 points and X(E) = 0.69625 USD per AUD.

For a creation request containing n baskets, the one-sided Q0 rate is

$$h^{Q0}(n)=\frac{1300}{nK_E}+0.000175+\frac{0.75}{2F_E}+\frac{0.00005}{2X_E}+0.0001+\frac{0.0002}{2}.$$

The terms are fixed creation fees, variable creation charges, futures and FX half-spreads, one-sided margin, and half the full basis/EFP allowance. The configured scenarios use n = 1, n = 5 and the zero-fixed-fee limit `infinity`; only the fixed charge changes across these scenarios.

Q1 replaces the two fixed hedge-spread terms with contemporaneous valid quotes at the selected information time:

$$h_t^{Q1}(n)=\frac{1300}{nK_E}+0.000175+\frac{F_{a,t}-F_{b,t}}{2F_{m,t}}+\frac{X_{a,t}-X_{b,t}}{2X_{m,t}}+0.0001+0.0001.$$

The midpoint subscripts denote arithmetic bid/ask midpoints. The FX series is indicative, so the Q1 rate is a cost scenario rather than an observed executable hedge cost. For either rate hₜ,

$$B_t^{raw}=V_t(1-h_t),\qquad A_t^{raw}=V_t(1+h_t),\qquad W_t^{raw}=2V_th_t.$$

With δ = AUD 0.01, bid is floored and ask is ceiled to the tick grid:

$$B_t^{tick}=\delta\left\lfloor B_t^{raw}/\delta\right\rfloor,\qquad A_t^{tick}=\delta\left\lceil A_t^{raw}/\delta\right\rceil.$$

The implementation converts inputs through Decimal and uses exact integer quotients for tick selection. It adds no rounding epsilon. Rounding widens the raw quote by less than two ticks and can move the centre by up to half a tick. A leave-one-cost-out rounded width change is a counterfactual; such changes need not add to the total rounded width.

## Directional hedge mapping

The [directional calculation](../src/spread/directional.py) uses

$$g(F,X)=\frac{S_0(F/F_0)+C_0}{DX},\qquad L_t=g(F_{b,t},X_{a,t}),\qquad U_t=g(F_{a,t},X_{b,t}).$$

The lower value pairs the futures bid with the FX ask; the upper value pairs the futures ask with the FX bid. The P-D centre is (Lₜ + Uₜ) / 2. For a nonhedge one-sided cost c and the baseline P2 value Vₜ, Q-D uses Bₜ = Lₜ − Vₜc and Aₜ = Uₜ + Vₜc, then applies the same outward tick rule. Futures and FX spreads are already embedded in Lₜ and Uₜ and are not added again. The engine retains the small difference between Decimal midpoint valuation and the floating-point P2 output as a numerical diagnostic.

## Information availability

The [intraday module](../src/intraday/processing.py) uses timezone-aware UTC and a five-second grid. The selected session is 10:00 inclusive to 16:00 exclusive Australia/Sydney, yielding 4,320 labels per venue. A0 assumes a Close observation labelled t becomes available at t + 5 seconds. The start-label interpretation is an unverified research assumption. A1 uses one earlier hedge bar with the same target market label. Exact joins are used without interpolation, forward fill or as-of matching.

Forward predictions use a separate clock. The decision time is t; the target Close is labelled t and assumed available at t + 5 seconds. The latest permitted hedge label is t − 5 seconds. Strict market history must have availability strictly before t, so its latest label is t − 10 seconds. Boundary controls permit availability equal to t and use label t − 5 seconds. Strict and boundary results must be distinguished.

In [build_predictions](../src/forecasting/models.py), a historical market gap is ASX midpoint minus P2 at the same historical label. The rolling correction adds the median of 60 required consecutive strict-history gaps to currently known P2. The fixed correction uses the first 360 session gaps only after all become strictly available. Missing or incomplete required history falls back to known P2 without substituting a different timestamp. Matched own-venue and ASX persistence controls use the corresponding strict or boundary clock. The [forward guide](FORECASTING.md) describes the calculation entry point and output scope.

## Evaluation

[evaluate_pricing and evaluate_quotes](../src/integration/evaluation.py) intersect valid model observations within each venue, model group, reference and timing scenario. Comparisons share the same retained labels and give each label equal weight. For model value Vₜ and the venue midpoint Mₜ,

$$e_t=V_t-M_t,\qquad e_t^{bps}=10^4(V_t-M_t)/M_t.$$

Bias is mean signed error, MAE is mean absolute error, and RMSE is the square root of mean squared error. Quote bid, ask, centre and full width are evaluated separately, both before and after rounding. Their market-relative basis-point errors use the same venue midpoint denominator. These errors differ from a one-sided cost rate relative to model value.

The population decomposition is MSE = Bias² + mean[(eₜ − mean(e))²]. For centre error e(c) and full-width error e(w), bid error equals e(c) − e(w)/2 and ask error equals e(c) + e(w)/2. These identities require a common sample and consistent units.

## Interpretation and extensions

Daily proxy-beta estimation, NQ pressure tests and quote-state clustering have separate [diagnostic APIs](../src/diagnostics/README.md). Their historical data, model training and information sets are distinct from the core valuation comparison. Random seeds are reproducibility parameters; changing them changes the experiment. The baseline valuation remains unit beta.

The study describes one day's quotes under stated source and timing assumptions. Agreement with observed midpoints does not identify true NAV; indicative FX spreads do not establish executable costs. The historical futures mapping and close availability are not independently verified. Neither error reductions nor descriptive clusters establish cross-day prediction, executable arbitrage or trading profit. Empirical extensions displayed in the reader remain saved results unless their separate calculations are rerun, as explained in the [reproduction guide](REPRODUCIBILITY.md).
