"""benchmark/labels/relevance/: rater packets follow the frozen sampling rule and stay blind (#184)."""

import importlib.util
import json

import pytest

from clickless.config import repo_path

REL = repo_path("benchmark/labels/relevance")
_spec = importlib.util.spec_from_file_location("build_relevance_packets",
                                               repo_path("scripts/build_relevance_packets.py"))
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

PLAN_KEYS = {"plan_id", "stops", "totals", "grade", "note"}
STOP_KEYS = {"station_name", "connector", "port_power_kw", "charge_min_est", "detour_min",
             "arrive_soc_pct", "depart_soc_pct", "amenities"}  # fmt: skip
TOTAL_KEYS = {"drive_min", "charge_min", "detour_min", "n_stops", "arrival_soc_pct"}


GRADES = {0, 1, 2, 3}


def _ungraded(rows):
    """The packet as built: every plan without the rater's `grade` and `note`."""
    return [{**r, "plans": [{k: v for k, v in p.items() if k not in ("grade", "note")} for p in r["plans"]]}
            for r in rows]


def _rows(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    return lines[0], [json.loads(ln) for ln in lines[1:] if ln.strip()]


def test_round_robin_follows_fixed_category_order_and_fills_short_categories():
    eligible = {c: [f"{c}-{n}" for n in range(6)] for c in build.CATEGORIES}
    picked = build.select(eligible)
    counts = [sum(p.startswith(c + "-") for p in picked) for c in build.CATEGORIES]
    assert len(picked) == 30 and counts == [4, 4, 4, 4, 4, 4, 3, 3]
    assert picked == build.select(eligible)  # seeded, reproducible

    short = {"rural": ["r1"], "urban": [f"u{n}" for n in range(40)]}
    picked = build.select(short)
    assert len(picked) == 30 and picked.count("r1") == 1  # the short category is filled from others
    assert sorted(build.select({"urban": ["u1", "u2"]})) == ["u1", "u2"]  # fewer than 30: take all


def test_packets_match_the_selection_and_hide_config_rank_cost_and_gold():
    """Holds for ungraded packets and for packets a rater has filled in (#210)."""
    sel_path = REL / "selection.json"
    if not sel_path.exists():
        pytest.skip("relevance packets not built yet")
    sel = json.loads(sel_path.read_text(encoding="utf-8"))
    test_items = build.load_test_items()
    assert sel["seed"] == 573 and sel["n_selected"] == len(sel["selected_ids"]) == min(30, sel["n_eligible"])
    assert sel["shortfall"] == 30 - sel["n_selected"]

    packets = {r: _rows(REL / "packets" / f"{r}.jsonl") for r in build.RATERS}
    assert set(p.stem for p in (REL / "packets").glob("*.jsonl")) == set(build.RATERS)
    (_, first), (_, second) = packets.values()
    assert _ungraded(first) == _ungraded(second)  # same pool, same order; only grades/notes differ

    for rater, (header, rows) in packets.items():
        assert header.startswith(f"// Relevance packet for {rater} ")
        assert [r["id"] for r in rows] == sel["selected_ids"]
        for row in rows:
            item = test_items[row["id"]]
            assert set(row) == {"id", "text", "plans"} and row["text"] == item.text
            assert item.author not in build.RATERS
            assert [p["plan_id"] for p in row["plans"]] == [f"P{n}" for n in range(1, len(row["plans"]) + 1)]
            assert len(row["plans"]) >= 2 and len(row["plans"]) == sel["plans_per_item"][row["id"]]
            for plan in row["plans"]:
                assert set(plan) == PLAN_KEYS and isinstance(plan["note"], str)
                grade = plan["grade"]  # empty until graded, then an integer 0-3 (not a bool or float)
                assert grade is None or (type(grade) is int and grade in GRADES), (row["id"], plan["plan_id"], grade)
                assert set(plan["totals"]) == TOTAL_KEYS
                for stop in plan["stops"]:
                    assert set(stop) == STOP_KEYS
                    assert all(set(a) == {"name", "category", "wheelchair"} for a in stop["amenities"])
