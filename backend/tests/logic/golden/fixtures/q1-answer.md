# Where income and clinic visits part ways in Westmark

Higher-income areas in Westmark generally have lower modeled rates of clinic visits. Some places depart from that pattern: North Alder and Fenwick have more adult visits than their income and age composition would predict, while Calder Heights has more repeat visits. These are useful places to investigate. They are not, on this evidence, places where a cause has been established. [C4] [C6] [C8] [C11]

Income has little relationship with road traffic across the included areas. That does not mean residents necessarily have the outcomes one might expect. The analysis has not estimated a traffic–visits relationship. [C3] [C5] [C11]

## Income and visits: the association we measured

The main analysis covers 212 survey areas with usable income and age estimates and populations of at least 1,000. The town names below are common labels, not assertions that an area and a municipality have identical boundaries. [F6] [F14] [A18]

Household income comes from the 2019–2023 income survey, in 2023 dollars. Visit estimates come from the 2025 health survey release. [F12] [F2] [A1]

| Survey measure | Income–prevalence correlation |
|---|---:|
| Clinic visits | −0.612 |
| Repeat visits | −0.774 |
| Missed appointments | −0.735 |
| Home visits | +0.411 |
| Travel over 30 minutes | +0.286 |

These are Spearman rank correlations: negative values mean higher-income areas tend to have lower estimates. They do not show that changing an area's income would change its visits. [F14] [F15]

“Predicted” here is a statistical benchmark, not a target. The difference between the estimate and the fitted value is the model residual. [F15]

## Well-off areas above the prediction

The top income quarter begins at $118,430 in this cohort. The shortlist requires income minus its published margin of error to remain above that threshold. [F14] [F20]

| Postal place | Area | Median household income | Measure | Survey estimate | Income-and-age prediction | Difference |
|---|---|---:|---|---:|---:|---:|
| North Alder | 00417 | $141,350 | Clinic visits | 9.4% | 8.28% | +1.12 pp |
| Fenwick | 00410 | $126,905 | Clinic visits | 9.5% | 8.45% | +1.05 pp |
| Calder Heights | 00432 | $198,760 | Repeat visits | 10.8% | 7.39% | +3.41 pp |

Here and below, **pp means percentage points**, not a relative percentage increase. Names: [A18]. Estimates and model results: [F14] [F20].

Among the 241 captured areas, the median estimate is 9.0%, the 75th percentile is 9.7% and the 90th percentile is 10.2%. North Alder is around the 67th percentile and Fenwick around the 70th. [C10]

The residuals remain positive with different population cutoffs and quadratic terms, although quadratic models reduce the Calder Heights residual to roughly 2.41–2.63 percentage points. These checks show persistence, not significance. [F14]

## Lower-income areas below the prediction

| Postal place | Area | Median household income | Visits below prediction | Repeat visits below prediction |
|---|---|---:|---:|---:|
| Old Quarry | 00406 | $61,240 | 1.37 pp | 1.52 pp |
| Lower Marsh | 00407 | $64,905 | 1.31 pp | 1.68 pp |
| East Ferry | 00451 | $58,115 | 0.42 pp | 0.39 pp |

These areas have populations of at least 5,000. “Lower-income” is relative to this cohort: the bottom quarter ends at $72,310. For a substantially lower-income example, 00482 has household income of $33,870 and residuals 4.91 points below prediction. [F24] [A18]

## Traffic: a separate comparison

The correlations with income are −0.041 for daily vehicles, −0.048 for lorries, −0.029 for idling and +0.083 for heavy vehicles. [C3] [F20]

| Postal place | Area | Median household income | Modeled index, µg/m³ | Cohort percentile |
|---|---|---:|---:|---:|
| Porthaven | 00430 | $139,420 | 0.914 | 99.2 |
| Kestrel | 00411 | $142,185 | 0.873 | 98.7 |
| North Alder | 00417 | $141,350 | 0.487 | 77.9 |

These are **modeled 2019 estimates**, averaged over each area's land with at least 95% coverage required. Later measures use 2018–2020 data. [F19] [F22]

## What can be said about causality

**None of these findings establishes a causal effect.** A crossover study of 60 adults describes a short-term effect of walking beside a busy road. It does not explain how many adults visit a clinic. That preserves the distinction between **making a condition worse** and **explaining how many adults have it**. [C12] [F28]

| Connection | Evidence held | Supported interpretation |
|---|---|---|
| Income and visits | Area-level correlations | Statistical association; no demonstrated effect |
| Residuals and traffic in the same area | Overlap of separate screens | Co-occurrence; not tested |

Sources for this table: [C3] [C11] [C12] [F15] [F22] [F28].

## Scope

The captured slice contains 241 of the 248 areas. Income, age and population filters reduce the cohort to 212. The comparisons are exploratory, with multiple outcomes examined. [F6] [F14] [F24]

Reproduce the calculations with `python3 tools/analyze_income.py` and `python3 tools/analyze_traffic.py`. Outputs are in `analysis/`. [F15] [F22]
