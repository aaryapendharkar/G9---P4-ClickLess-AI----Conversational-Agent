"""nDCG@3 per configuration on the graded relevance subset (#184), from a regenerated TEST run.

    python scripts/compute_ndcg.py                       # default run folder below
    python scripts/compute_ndcg.py evaluations/final/relevance_regen_<stamp>

Reads the four harness outputs (`<config>_items_*.json`) and `relevance_key.json` in the run folder, the
graded packets and `selection.json` under benchmark/labels/relevance/, and writes
evaluations/final/ndcg.json and ndcg.md. Nothing is run; every number comes from saved outputs.

Before computing, it checks the outputs independently of the run's match report: frozen commit, clean tree,
frozen snapshot, pinned model digest, exactly the selected items, the pool rebuilt from `ranked_top3` equal to
the key's plan keys, and the station names of every keyed plan equal to the packet's. Any mismatch aborts.

Scoring follows the frozen rule (benchmark/labels/relevance/README.md) through the repository's own
`pooled_ndcg_at_k`; CIs and paired tests use `bootstrap_ci` and `wilcoxon` (evaluation.metrics.stats) with the
same resamples and seed as the other metrics. Owner: Ian.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from evaluation.metrics.planning import ndcg_at_k_single, plan_key, pooled_ndcg_at_k  # noqa: E402
from evaluation.metrics.stats import bootstrap_ci, wilcoxon  # noqa: E402

CONFIGS = ("A", "B", "C", "C-noKG")
PAIRS = (("A", "B"), ("A", "C"), ("B", "C"), ("C", "C-noKG"))  # the report's pairs (evaluation.report.PAIRS)
RATERS = ("manas", "aarya")
FROZEN_COMMIT = "e810f934b0fe853c4a44813d3f03fdaecb7c8643"
SNAPSHOT_PREFIX = "snapshot:96dfbabb4837 (frozen"
MODEL_DIGEST_PREFIX = "500a1f067a9f"
K, N_BOOT, SEED = 3, 10_000, 573
REL = REPO / "benchmark" / "labels" / "relevance"
FINAL = REPO / "evaluations" / "final"
DEFAULT_RUN = FINAL / "relevance_regen_20261207T111944Z"

PROVENANCE = ("TEST outputs for the 21-item relevance subset were regenerated at frozen commit e810f93 "
              "(snapshot 96dfbabb4837, qwen3:8b 500a1f067a9f) on a Colab T4 after the original run directory "
              "was lost; 21/21 items reproduced the graded plans exactly; 0 LLM fallbacks.")
REGEN_NOTE = ("Regenerated with scripts/regen_relevance.ipynb; nDCG computed with scripts/compute_ndcg.py.")
KEY_NOTE = "The key was kept private during grading; it is published after grading closed, for reproducibility."
LABELS_NOTE = ("The relevance grades are reported as labels, not as a blind double annotation: the second "
               "rater's file was submitted after the first was already on main, so independence cannot be "
               "shown and no agreement statistic (κ) is reported (#218). The two files agree on all 70 plans, "
               "so the gain (mean of the two grades) equals either rater's grade and no pair needed adjudication.")
HANDLING = ("Gain = mean of the two raters' grades, and a returned plan outside the item's pool gets gain 0 "
            "(benchmark/labels/relevance/README.md). The ideal ranking is the best 3 of all pooled graded plans "
            "for the item (A, B, C, C-noKG; `pooled_ndcg_at_k`, #197). An item a configuration returned no plan "
            "for (empty `ranked_top3`, e.g. rejected_incomplete) scores 0 and stays in the denominator "
            "(`pooled_ndcg_at_k`). An `infeasible` result still records the ranker's relaxed plans in "
            "`ranked_top3`, and those are scored as returned. An item whose pooled plans are all graded 0 has "
            "ideal DCG 0, so nDCG is undefined; `ndcg_at_k` leaves it out for every configuration alike.")


def load_packet(rater: str) -> dict[str, dict[str, Any]]:
    lines = (REL / "packets" / f"{rater}.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(ln) for ln in lines if ln.strip() and not ln.lstrip().startswith("//")]
    return {r["id"]: r for r in rows}


def load_runs(run_dir: Path, ids: list[str]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    runs, problems = {}, []
    for c in CONFIGS:
        (path,) = run_dir.glob(f"{c}_items_*.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        m = data["run_metadata"]
        if m["git_commit"] != FROZEN_COMMIT or m["git_dirty"]:
            problems.append(f"{c}: commit {m['git_commit']} dirty={m['git_dirty']}")
        if not str(m["snapshot_id"]).startswith(SNAPSHOT_PREFIX):
            problems.append(f"{c}: snapshot {m['snapshot_id']}")
        if c != "A" and (not str(m["model_digest"]).startswith(MODEL_DIGEST_PREFIX) or m["digest_check"] != "match"):
            problems.append(f"{c}: model digest {m['model_digest']} ({m['digest_check']})")
        if sorted(r["id"] for r in data["rows"]) != sorted(ids):
            problems.append(f"{c}: rows are not exactly the selected ids")
        runs[c] = {"file": path.name, "rows": {r["id"]: r for r in data["rows"]}}
    return runs, problems


def load_grades(runs, ids, key) -> tuple[dict[str, dict[tuple[str, ...], float]], dict[str, int], list[str]]:
    packets = {r: load_packet(r) for r in RATERS}
    grades, problems, agreement = {}, [], {"pairs_identical": 0, "pairs_differing_by_2_or_more": 0}
    for i in ids:
        first = {p["plan_id"]: p for p in packets[RATERS[0]][i]["plans"]}
        second = {p["plan_id"]: p for p in packets[RATERS[1]][i]["plans"]}
        if set(key.get(i, {})) != set(first):
            problems.append(f"{i}: key plan ids {sorted(key.get(i, {}))} != packet {sorted(first)}")
            continue
        g = {}
        for pid, p in first.items():
            a, b = p["grade"], second[pid]["grade"]
            agreement["pairs_identical"] += a == b
            agreement["pairs_differing_by_2_or_more"] += abs(a - b) >= 2
            g[tuple(key[i][pid]["plan_key"])] = (a + b) / 2
        grades[i] = g
        pool: dict[tuple[str, ...], dict[str, Any]] = {}
        for c in CONFIGS:
            for e in runs[c]["rows"][i].get("ranked_top3") or []:
                pool.setdefault(plan_key(e), e)
        if set(pool) != set(g):
            problems.append(f"{i}: pool rebuilt from ranked_top3 != the key's plan keys")
        for pid, p in first.items():
            e = pool.get(tuple(key[i][pid]["plan_key"]))
            if e is None or [s["station_name"] for s in e["stops"]] != [s["station_name"] for s in p["stops"]]:
                problems.append(f"{i} {pid}: station names differ from the packet")
    return grades, agreement, problems


def compute(run_dir: Path) -> dict[str, Any]:
    ids = json.loads((REL / "selection.json").read_text(encoding="utf-8"))["selected_ids"]
    key = json.loads((run_dir / "relevance_key.json").read_text(encoding="utf-8"))
    runs, problems = load_runs(run_dir, ids)
    grades, agreement, more = load_grades(runs, ids, key)
    problems += more
    if problems:
        raise SystemExit("checks failed:\n  " + "\n  ".join(problems))

    ranked = {c: {i: [plan_key(e) for e in runs[c]["rows"][i].get("ranked_top3") or []] for i in ids} for c in CONFIGS}
    status = {c: {i: runs[c]["rows"][i]["status"] for i in ids} for c in CONFIGS}
    ideal_zero = [i for i in ids if max(grades[i].values()) == 0]
    scored = [i for i in ids if i not in ideal_zero]

    per_item, results = {}, {}
    for c in CONFIGS:
        vals = {i: ndcg_at_k_single([grades[i].get(k, 0.0) for k in ranked[c][i]], K, list(grades[i].values()))
                for i in scored}
        mean = pooled_ndcg_at_k(ranked[c], grades, K)
        assert math.isclose(mean, sum(vals.values()) / len(vals)), c
        lo, hi = bootstrap_ci(list(vals.values()), n=N_BOOT, seed=SEED)
        no_plan = {i: status[c][i] for i in scored if not ranked[c][i]}
        per_item[c] = vals
        results[c] = {"ndcg_at_3": mean, "ci95": [lo, hi], "n_items": len(vals),
                      "n_no_plan_scored_0": len(no_plan), "no_plan_items": no_plan}

    paired = []
    for a, b in PAIRS:
        xa, xb = [per_item[a][i] for i in scored], [per_item[b][i] for i in scored]
        paired.append({"pair": f"{a} vs {b}", "mean_diff": (sum(xa) - sum(xb)) / len(xa), **wilcoxon(xa, xb),
                       "n_a_higher": sum(x > y for x, y in zip(xa, xb, strict=True)),
                       "n_b_higher": sum(x < y for x, y in zip(xa, xb, strict=True))})

    rel_run = run_dir.resolve().relative_to(REPO).as_posix()
    return {
        "provenance": PROVENANCE, "regeneration": REGEN_NOTE, "key": KEY_NOTE, "labels": LABELS_NOTE,
        "handling": HANDLING,
        "frozen_commit": FROZEN_COMMIT, "original_run": "20261128T100314Z (lost)", "regenerated_run": f"{rel_run}/",
        "selection": "benchmark/labels/relevance/selection.json",
        "grades": "benchmark/labels/relevance/packets/{manas,aarya}.jsonl (#210, #218)",
        "metric": "nDCG@3 (evaluation.metrics.planning.pooled_ndcg_at_k)", "k": K,
        "bootstrap": {"method": "percentile, evaluation.metrics.stats.bootstrap_ci", "n": N_BOOT, "seed": SEED},
        "paired_test": "Wilcoxon signed-rank, two-sided (evaluation.metrics.stats.wilcoxon; zero differences dropped)",
        "items_selected": len(ids), "items_scored": len(scored), "items_ideal_dcg_zero": ideal_zero,
        "n_plans": sum(len(g) for g in grades.values()),
        "grades_agreement": {"raters": list(RATERS), **agreement},
        "runs": {c: f"{rel_run}/{runs[c]['file']}" for c in CONFIGS},
        "llm_fallbacks": {c: sum(r.get("parser_used") == "rules_fallback" for r in runs[c]["rows"].values())
                          for c in CONFIGS},
        "parser_used": {c: sorted({str(r.get("parser_used")) for r in runs[c]["rows"].values()}) for c in CONFIGS},
        "results": results, "paired": paired,
        "per_item": {i: {**{c: per_item[c].get(i) for c in CONFIGS}, "status": {c: status[c][i] for c in CONFIGS}}
                     for i in ids},
    }


def _clean(x: Any) -> Any:
    if isinstance(x, float) and math.isnan(x):
        return None
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    return x


def _f3(x: float | None) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.3f}"


def markdown(d: dict[str, Any]) -> str:
    run_name = Path(d["regenerated_run"]).name
    res = d["results"]
    lines = ["# nDCG@3 on the relevance subset (TEST, #184)", "",
             f"**Provenance.** {d['provenance']} {d['regeneration']} Outputs, match report and rebuilt key: "
             f"[`{run_name}/`]({run_name}).", "",
             f"**Key.** {d['key']}", "",
             f"**Labels.** {d['labels']}", "",
             f"**How items are scored.** {d['handling']}", "",
             f"21 items selected (shortfall 9 against the target of 30, `selection.json`), "
             f"{d['n_plans']} graded plans. {len(d['items_ideal_dcg_zero'])} items have every pooled plan graded 0 "
             f"and are left out for all configurations ({', '.join(d['items_ideal_dcg_zero'])}), "
             f"so **n = {d['items_scored']}** items are scored.",
             "", "## nDCG@3", "",
             f"95% percentile bootstrap CIs over items ({d['bootstrap']['n']:,} resamples, "
             f"seed {d['bootstrap']['seed']}, "
             "`evaluation.metrics.stats.bootstrap_ci`, as for the other metrics).", "",
             "| Config | nDCG@3 | 95% CI | n | no plan (scored 0) |", "|---|---:|---|---:|---|"]
    for c in CONFIGS:
        r = res[c]
        no_plan = ", ".join(f"{i} ({s})" for i, s in r["no_plan_items"].items()) or "none"
        lines.append(f"| {c} | {_f3(r['ndcg_at_3'])} | [{_f3(r['ci95'][0])}, {_f3(r['ci95'][1])}] | "
                     f"{r['n_items']} | {no_plan} |")
    lines += ["", "## Paired comparisons", "",
              "Wilcoxon signed-rank, two-sided, on per-item nDCG@3 over the same items "
              "(`evaluation.metrics.stats.wilcoxon`; zero differences are dropped, and with no non-zero difference "
              "the test is undefined).", "",
              "| Pair | mean difference | non-zero pairs | first higher / second higher | W | p |",
              "|---|---:|---:|---|---:|---:|"]
    for p in d["paired"]:
        undefined = p["p_value"] is None or math.isnan(p["p_value"])
        lines.append(f"| {p['pair']} | {p['mean_diff']:+.3f} | {p['n_nonzero']} of {p['n']} | "
                     f"{p['n_a_higher']} / {p['n_b_higher']} | {_f3(p['statistic'])} | "
                     f"{'n/a (all differences 0)' if undefined else _f3(p['p_value'])} |")
    lines += ["", "B, C and C-noKG return the same top 3 in the same order on every scored item, so their nDCG@3 is "
              "identical, A vs C equals A vs B, and the B–C and C–C-noKG tests are undefined. On this subset neither "
              "the KG nor Config C's other components change the ranking. With n = "
              f"{d['items_scored']} the CIs are wide; treat the A–B and A–C results as indicative.", "",
              "## Per item", "", "Status in parentheses is the PlanResult status when it is not `ok`.", "",
              "| Item | A | B | C | C-noKG |", "|---|---:|---:|---:|---:|"]
    for i, v in d["per_item"].items():
        cells = []
        for c in CONFIGS:
            s = v["status"][c]
            cells.append(("excluded (ideal 0)" if v[c] is None else _f3(v[c])) + ("" if s == "ok" else f" ({s})"))
        lines.append(f"| {i} | " + " | ".join(cells) + " |")
    lines += ["", f"Run files: {', '.join(f'`{Path(p).name}`' for p in d['runs'].values())}. "
              f"LLM fallbacks: {', '.join(f'{c} {n}' for c, n in d['llm_fallbacks'].items())}."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", type=Path, nargs="?", default=DEFAULT_RUN)
    args = ap.parse_args()
    d = compute(args.run_dir)
    (FINAL / "ndcg.json").write_text(json.dumps(_clean(d), indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                                     encoding="utf-8")
    (FINAL / "ndcg.md").write_text(markdown(d), encoding="utf-8")
    for c in CONFIGS:
        r = d["results"][c]
        print(f"{c:7} nDCG@3 {_f3(r['ndcg_at_3'])} [{_f3(r['ci95'][0])}, {_f3(r['ci95'][1])}] n={r['n_items']}")
    for p in d["paired"]:
        print(f"{p['pair']:12} diff {p['mean_diff']:+.3f}  p={_f3(p['p_value'])}")


if __name__ == "__main__":
    main()
