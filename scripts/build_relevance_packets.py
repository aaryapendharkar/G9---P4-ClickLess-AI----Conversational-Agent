"""Build the blind rater packets for graded relevance (#184) from a saved final TEST run.

Applies the sampling rule fixed in benchmark/labels/relevance/README.md (#198) once, to the run's
saved `ranked_top3`. No configuration is run.

    python scripts/build_relevance_packets.py results/20261128T100314Z

Writes:
  benchmark/labels/relevance/packets/<rater>.jsonl   one per rater: request text + pooled plans
                                                    under neutral ids, grade/note left blank
  benchmark/labels/relevance/selection.json          selected ids, eligible and per-category counts
  <run>/relevance_key.json                           PRIVATE: neutral plan id -> plan key and the
                                                    configs/ranks that returned it. It stays next
                                                    to the run (results/ is git-ignored), never in
                                                    the rater packets or the repository.
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from evaluation.metrics.planning import plan_key  # noqa: E402
from evaluation.schema import BenchmarkItem  # noqa: E402

TEST_FILE = REPO / "benchmark" / "requests" / "test" / "test.jsonl"


def load_test_items() -> dict[str, BenchmarkItem]:
    """The frozen TEST items, read as UTF-8 whatever the platform's default encoding, so the
    packet `text` is byte-for-byte the frozen benchmark text (as the run saw it)."""
    lines = TEST_FILE.read_text(encoding="utf-8").splitlines()
    items = [BenchmarkItem.model_validate(json.loads(ln)) for ln in lines
             if ln.strip() and not ln.lstrip().startswith("//")]
    return {i.id: i for i in items}

SEED = 573
N_ITEMS = 30
RATERS = ("manas", "aarya")
CONFIGS = ("A", "B", "C", "C-noKG")  # also the order that decides which duplicate copy is shown
CATEGORIES = ("accessibility", "conflicting_prefs", "incomplete", "multi_stop",
              "priority_tradeoff", "rural", "sparse_charging", "urban")  # fmt: skip
OUT_DIR = REPO / "benchmark" / "labels" / "relevance"
HEADER = ("// Relevance packet for {rater} ({n} items, {m} plans). Grade every plan 0-3 per "
          "benchmark/labels/relevance/README.md using only what is shown; put the grade in `grade` "
          "and any reason in `note`. Do not run the system, open the run's result files or look at "
          "the gold request, and don't discuss items until both files are in. Keep id, text and "
          "plan_id unchanged.")


def _round(value: Any, digits: int = 1) -> Any:
    return round(value, digits) if isinstance(value, (int, float)) and not isinstance(value, bool) else value


def shown_plan(entry: dict[str, Any]) -> dict[str, Any]:
    """Only the fields a rater may see (README, "What a rater sees")."""
    stops = [{
        "station_name": s["station_name"],
        "connector": s["connector"],
        "port_power_kw": _round(s["port_power_kw"]),
        "charge_min_est": _round(s["charge_min_est"]),
        "detour_min": _round(s["detour_min"]),
        "arrive_soc_pct": _round(s["arrive_soc_pct"]),
        "depart_soc_pct": _round(s["depart_soc_pct"]),
        "amenities": [{"name": a["name"], "category": a["category"], "wheelchair": a["wheelchair"]}
                      for a in s.get("amenities", [])],
    } for s in entry["stops"]]
    t = entry["totals"]
    totals = {k: _round(t[k]) for k in ("drive_min", "charge_min", "detour_min", "n_stops", "arrival_soc_pct")}
    return {"stops": stops, "totals": totals}


def load_run(run_dir: Path) -> tuple[dict[str, dict[str, list[dict[str, Any]]]], dict[str, Any]]:
    """config -> item id -> saved ranked_top3, plus the run's commit/snapshot metadata."""
    ranked: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for cfg in CONFIGS:
        (path,) = run_dir.glob(f"{cfg}_test_*.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["split"] == "test", path
        ranked[cfg] = {row["id"]: row["ranked_top3"] or [] for row in data["rows"]}
    meta = json.loads((run_dir / "report_inputs.json").read_text(encoding="utf-8"))
    return ranked, meta


def build_pool(item_id: str, ranked: dict[str, dict[str, list[dict[str, Any]]]]):
    """Deduplicated pool in first-met order (A, B, C, C-noKG, each in rank order)."""
    pool: dict[tuple[str, ...], dict[str, Any]] = {}
    for cfg in CONFIGS:
        for rank, entry in enumerate(ranked[cfg].get(item_id, []), start=1):
            key = plan_key(entry)
            slot = pool.setdefault(key, {"entry": entry, "returned_by": []})
            slot["returned_by"].append({"config": cfg, "rank": rank})
    return pool


def select(eligible_by_category: dict[str, list[str]], n: int = N_ITEMS, seed: int = SEED) -> list[str]:
    """Steps 1-4 of the sampling rule: one generator, categories in fixed order, round robin."""
    rng = random.Random(seed)
    queues = {}
    for cat in CATEGORIES:
        ids = sorted(eligible_by_category.get(cat, []))
        rng.shuffle(ids)
        queues[cat] = ids
    picked: list[str] = []
    while len(picked) < n and any(queues.values()):
        for cat in CATEGORIES:
            if len(picked) == n:
                break
            if queues[cat]:
                picked.append(queues[cat].pop(0))
    return picked


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", type=Path)
    args = ap.parse_args()
    run_dir = args.run_dir.resolve()

    items = load_test_items()
    ranked, meta = load_run(run_dir)
    assert set().union(*(set(r) for r in ranked.values())) <= set(items)

    pools = {item_id: build_pool(item_id, ranked) for item_id in items}
    excluded_author = sorted(i for i, it in items.items() if it.author in RATERS)
    small_pool = sorted(i for i, it in items.items() if it.author not in RATERS and len(pools[i]) < 2)
    eligible = sorted(i for i, it in items.items() if it.author not in RATERS and len(pools[i]) >= 2)
    by_cat: dict[str, list[str]] = {c: [] for c in CATEGORIES}
    for i in eligible:
        by_cat[items[i].category].append(i)
    picked = select(by_cat)

    packet_rows, key = [], {}
    for item_id in picked:
        slots = list(pools[item_id].items())
        random.Random(f"{SEED}:{item_id}").shuffle(slots)
        plans, item_key = [], {}
        for n, (pkey, slot) in enumerate(slots, start=1):
            pid = f"P{n}"
            plans.append({"plan_id": pid, **shown_plan(slot["entry"]), "grade": None, "note": ""})
            item_key[pid] = {"plan_key": list(pkey), "returned_by": slot["returned_by"]}
        packet_rows.append({"id": item_id, "text": items[item_id].text, "plans": plans})
        key[item_id] = item_key

    n_plans = sum(len(r["plans"]) for r in packet_rows)
    (OUT_DIR / "packets").mkdir(parents=True, exist_ok=True)
    for rater in RATERS:
        lines = [HEADER.format(rater=rater, n=len(packet_rows), m=n_plans)]
        lines += [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in packet_rows]
        (OUT_DIR / "packets" / f"{rater}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    script_commit = subprocess.run(["git", "-C", str(REPO), "log", "-1", "--format=%H", "--", __file__],
                                   capture_output=True, text=True, check=True).stdout.strip()
    selection = {
        "rule": "benchmark/labels/relevance/README.md (#198)",
        "seed": SEED,
        "run": run_dir.name,
        "run_commit": meta["commit"],
        "snapshot_id": sorted(set(meta["snapshot_id"].values())),
        "selection_script": "scripts/build_relevance_packets.py",
        "selection_script_commit": script_commit,
        "n_test_items": len(items),
        "n_excluded_rater_author": len(excluded_author),
        "n_excluded_pool_below_2": len(small_pool),
        "n_eligible": len(eligible),
        "eligible_by_category": {c: len(by_cat[c]) for c in CATEGORIES},
        "n_selected": len(picked),
        "shortfall": max(0, N_ITEMS - len(picked)),
        "selected_by_category": dict(Counter(items[i].category for i in picked)),
        "selected_ids": picked,
        "n_plans": n_plans,
        "plans_per_item": {r["id"]: len(r["plans"]) for r in packet_rows},
    }
    (OUT_DIR / "selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    (run_dir / "relevance_key.json").write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: selection[k] for k in ("n_eligible", "eligible_by_category", "n_selected",
                                                "selected_by_category", "n_plans", "shortfall")}, indent=1))


if __name__ == "__main__":
    main()
