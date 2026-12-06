"""Model-year handling in vehicle grounding (ADR 0023, #188).

A year written next to a curated vehicle's name must match that vehicle's model year. Otherwise
the vehicle stays unresolved: the request is rejected (Configs A/B) or clarified (Config C) before
retrieval or planning, and is never planned with another year's battery and charging data.
"""

import json
from pathlib import Path

import pytest

from clickless.config import load_config
from clickless.data import DataStore
from clickless.data.vehicles import load_curated_vehicles
from clickless.nlu import llm_parser
from clickless.pipeline import build_pipeline


@pytest.fixture(scope="module")
def curated():
    """The real curated table (one model year per vehicle): what a snapshot build carries."""
    return DataStore([], load_curated_vehicles(), [], {}, Path("."))


def ids(vehicles):
    return [v.vehicle_id for v in vehicles]


# ---------------------------------------------------------------- data layer: find_vehicles


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2024 ioniq 5", ["hyundai-ioniq-5-lr-rwd-2024"]),  # curated year: resolves as before
        ("my ioniq 5", ["hyundai-ioniq-5-lr-rwd-2024"]),  # no year: resolves as before
        ("2023 rivian r1s large pack", ["rivian-r1s-dual-large-2023"]),
        ("2022 ioniq 5", []),  # unavailable year: unresolved, never the 2024 row
        ("2022 hyundai ioniq 5", []),  # make between year and model
        ("ioniq 5 2022", []),  # year after the name
        ("2019 tesla model 3 rwd", []),
        ("2024 rivian r1s", []),  # the 2023 R1S is the curated one
        ("2025 kia ev9", []),
    ],
)
def test_stated_year_must_match_the_curated_model_year(curated, text, expected):
    assert ids(curated.find_vehicles(text)) == expected


def test_a_matching_year_keeps_a_genuine_tie_ambiguous(curated):
    assert sorted(ids(curated.find_vehicles("my 2024 model 3"))) == [
        "tesla-model-3-lr-awd-2024",
        "tesla-model-3-rwd-2024",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "trip by 2027 in my ioniq 5",  # a date, linked by "in my", is not a model year
        "in 2026 my tesla model 3 rwd",
        "for 2022 the ioniq 5",
        "1999 was a good year, my ioniq 5",  # outside 2010-2039
    ],
)
def test_years_that_are_not_next_to_the_vehicle_are_ignored(curated, text):
    assert len(curated.find_vehicles(text)) == 1


def test_model_year_conflict_names_the_year_and_the_curated_options(curated):
    year, options = curated.model_year_conflict("plan my 2022 Hyundai Ioniq 5 trip")
    assert year == 2022 and ids(options) == ["hyundai-ioniq-5-lr-rwd-2024"]
    assert curated.model_year_conflict("2024 ioniq 5") is None
    assert curated.model_year_conflict("my ioniq 5") is None
    assert curated.model_year_conflict("2022 unknown car") is None


def test_year_text_finds_a_year_the_vehicle_phrase_dropped(curated):
    """The LLM extraction may return "Ioniq 5" for "2022 Ioniq 5"; the full request still counts."""
    assert ids(curated.find_vehicles("ioniq 5")) == ["hyundai-ioniq-5-lr-rwd-2024"]
    assert curated.find_vehicles("ioniq 5", year_text="ioniq 5 . my 2022 hyundai ioniq 5 at 40%") == []


def test_clarification_answers_still_pick_among_the_offered_options(curated):
    offered = ["tesla-model-3-lr-awd-2024", "tesla-model-3-rwd-2024"]
    assert ids(curated.find_vehicles("the 2024 rwd one", among=offered)) == ["tesla-model-3-rwd-2024"]
    assert curated.find_vehicles("2019 model 3 rwd", among=offered) == []


# ---------------------------------------------------------------- pipeline: before retrieval/planning

TRIP = "Phoenix to Flagstaff in my {vehicle} with 65% battery"


def _no_planning(pipe, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("retrieval/planning must not run for an unresolved model year")

    monkeypatch.setattr(pipe, "plan_request", fail)
    return pipe


def test_config_a_rejects_an_unavailable_year_before_planning(store, monkeypatch):
    pipe = _no_planning(build_pipeline(load_config("A"), store), monkeypatch)
    r = pipe.run(TRIP.format(vehicle="2023 Spark LR"), request_id="year-a")
    assert r.status == "rejected_incomplete" and "vehicle_id" in r.notes
    assert r.request.vehicle_id is None and not r.alternatives


def test_config_b_rejects_even_when_the_extraction_drops_the_year(store, monkeypatch):
    extraction = {"origin": "Phoenix", "destination": "Flagstaff", "vehicle": "Spark LR", "start_soc_pct": 65}
    monkeypatch.setattr(llm_parser, "chat", lambda *args, **kwargs: json.dumps(extraction))
    pipe = _no_planning(build_pipeline(load_config("B"), store), monkeypatch)
    r = pipe.run(TRIP.format(vehicle="2023 Spark LR"), request_id="year-b")
    assert r.parser == "llm" and r.fallback_reason is None
    assert r.status == "rejected_incomplete" and r.request.vehicle_id is None


def test_config_c_asks_about_the_vehicle_before_planning(store, monkeypatch):
    pipe = _no_planning(build_pipeline(load_config("C"), store), monkeypatch)
    r = pipe.run(TRIP.format(vehicle="2023 Spark LR"), request_id="year-c")
    assert r.status == "needs_clarification" and r.clarification.field == "vehicle_id"
    assert r.request.vehicle_id is None


def test_the_curated_year_still_plans(store):
    r = build_pipeline(load_config("A"), store).run(TRIP.format(vehicle="2025 Spark LR"), request_id="year-ok")
    assert r.status == "ok" and r.request.vehicle_id == "fixture-spark-lr-2025"


def test_config_clarification_explains_model_year_conflict_and_options(store):
    from clickless.nlu.clarification import TemplateClarifier
    from clickless.nlu.rules_parser import RulesParser

    parsed = RulesParser(store).parse(
        "Phoenix to Flagstaff in my 2023 Spark LR with 65% battery", "year-question"
    )
    question = TemplateClarifier(store).question_for(parsed)

    assert question.field == "vehicle_id"
    assert "2023" in question.question and "2025" in question.question
    assert question.options == ["fixture-spark-lr-2025"]


def test_model_year_answer_can_pick_available_or_name_another_vehicle(store):
    from clickless.nlu.clarification import TemplateClarifier, merge_answer
    from clickless.nlu.rules_parser import RulesParser

    parsed = RulesParser(store).parse(
        "Phoenix to Flagstaff in my 2023 Spark LR with 65% battery", "year-answer"
    )
    question = TemplateClarifier(store).question_for(parsed)

    selected = merge_answer(parsed, question, "1", store)
    unavailable = merge_answer(parsed, question, "2023 Spark LR", store)
    other = merge_answer(parsed, question, "Comet AWD", store)

    assert selected.request.vehicle_id == "fixture-spark-lr-2025"
    assert unavailable.request.vehicle_id is None
    assert other.request.vehicle_id == "fixture-comet-awd-2026"
