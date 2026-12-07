# nDCG@3 on the relevance subset (TEST, #184)

**Provenance.** TEST outputs for the 21-item relevance subset were regenerated at frozen commit e810f93 (snapshot 96dfbabb4837, qwen3:8b 500a1f067a9f) on a Colab T4 after the original run directory was lost; 21/21 items reproduced the graded plans exactly; 0 LLM fallbacks. Regenerated with scripts/regen_relevance.ipynb; nDCG computed with scripts/compute_ndcg.py. Outputs, match report and rebuilt key: [`relevance_regen_20261207T111944Z/`](relevance_regen_20261207T111944Z).

**Key.** The key was kept private during grading; it is published after grading closed, for reproducibility.

**Labels.** The relevance grades are reported as labels, not as a blind double annotation: the second rater's file was submitted after the first was already on main, so independence cannot be shown and no agreement statistic (κ) is reported (#218). The two files agree on all 70 plans, so the gain (mean of the two grades) equals either rater's grade and no pair needed adjudication.

**How items are scored.** Gain = mean of the two raters' grades, and a returned plan outside the item's pool gets gain 0 (benchmark/labels/relevance/README.md). The ideal ranking is the best 3 of all pooled graded plans for the item (A, B, C, C-noKG; `pooled_ndcg_at_k`, #197). An item a configuration returned no plan for (empty `ranked_top3`, e.g. rejected_incomplete) scores 0 and stays in the denominator (`pooled_ndcg_at_k`). An `infeasible` result still records the ranker's relaxed plans in `ranked_top3`, and those are scored as returned. An item whose pooled plans are all graded 0 has ideal DCG 0, so nDCG is undefined; `ndcg_at_k` leaves it out for every configuration alike.

21 items selected (shortfall 9 against the target of 30, `selection.json`), 70 graded plans. 4 items have every pooled plan graded 0 and are left out for all configurations (hriday-026, hriday-024, hriday-014, hriday-002), so **n = 17** items are scored.

## nDCG@3

95% percentile bootstrap CIs over items (10,000 resamples, seed 573, `evaluation.metrics.stats.bootstrap_ci`, as for the other metrics).

| Config | nDCG@3 | 95% CI | n | no plan (scored 0) |
|---|---:|---|---:|---|
| A | 0.699 | [0.486, 0.884] | 17 | hriday-027 (rejected_incomplete), hriday-015 (rejected_incomplete) |
| B | 0.956 | [0.883, 1.000] | 17 | none |
| C | 0.956 | [0.883, 1.000] | 17 | none |
| C-noKG | 0.956 | [0.883, 1.000] | 17 | none |

## Paired comparisons

Wilcoxon signed-rank, two-sided, on per-item nDCG@3 over the same items (`evaluation.metrics.stats.wilcoxon`; zero differences are dropped, and with no non-zero difference the test is undefined).

| Pair | mean difference | non-zero pairs | first higher / second higher | W | p |
|---|---:|---:|---|---:|---:|
| A vs B | -0.258 | 6 of 17 | 0 / 6 | 0.000 | 0.026 |
| A vs C | -0.258 | 6 of 17 | 0 / 6 | 0.000 | 0.026 |
| B vs C | +0.000 | 0 of 17 | 0 / 0 | n/a | n/a (all differences 0) |
| C vs C-noKG | +0.000 | 0 of 17 | 0 / 0 | n/a | n/a (all differences 0) |

B, C and C-noKG return the same top 3 in the same order on every scored item, so their nDCG@3 is identical, A vs C equals A vs B, and the B–C and C–C-noKG tests are undefined. On this subset neither the KG nor Config C's other components change the ranking. With n = 17 the CIs are wide; treat the A–B and A–C results as indicative.

## Per item

Status in parentheses is the PlanResult status when it is not `ok`.

| Item | A | B | C | C-noKG |
|---|---:|---:|---:|---:|
| hriday-026 | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) |
| hriday-024 | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) |
| hriday-018 | 1.000 | 1.000 | 1.000 | 1.000 |
| hriday-030 | 0.516 | 0.758 | 0.758 | 0.758 |
| hriday-010 | 0.360 | 1.000 | 1.000 | 1.000 |
| hriday-014 | excluded (ideal 0) | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) |
| hriday-002 | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) | excluded (ideal 0) (infeasible) |
| hriday-027 | 0.000 (rejected_incomplete) | 1.000 | 1.000 | 1.000 |
| hriday-017 | 0.000 | 1.000 | 1.000 | 1.000 |
| hriday-029 | 1.000 | 1.000 | 1.000 | 1.000 |
| hriday-008 | 1.000 | 1.000 | 1.000 | 1.000 |
| ian-012 | 1.000 | 1.000 | 1.000 | 1.000 |
| hriday-004 | 1.000 | 1.000 | 1.000 | 1.000 |
| hriday-028 | 1.000 | 1.000 | 1.000 | 1.000 |
| ian-018 | 1.000 | 1.000 | 1.000 | 1.000 |
| hriday-009 | 1.000 | 1.000 | 1.000 | 1.000 |
| hriday-015 | 0.000 (rejected_incomplete) | 1.000 | 1.000 | 1.000 |
| hriday-006 | 1.000 | 1.000 | 1.000 | 1.000 |
| hriday-016 | 1.000 | 1.000 | 1.000 | 1.000 |
| ian-009 | 1.000 | 1.000 | 1.000 | 1.000 |
| ian-006 | 0.000 | 0.500 | 0.500 | 0.500 |

Run files: `A_items_20261207T114329Z.json`, `B_items_20261207T121604Z.json`, `C_items_20261207T124253Z.json`, `C-noKG_items_20261207T130936Z.json`. LLM fallbacks: A 0, B 0, C 0, C-noKG 0.
