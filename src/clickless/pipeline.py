"""End-to-end online pipeline (proposal Fig. 1). Owner: the week's integration captain.

`build_pipeline(load_config("A"))` wires the implementations named in the config. Adding a new
implementation = add it to the registry below + reference it from a config. No module should
need to import another module's internals.
"""

from __future__ import annotations

import os
import time
import uuid
from dataclasses import dataclass
from typing import Any

from .config import repo_path
from .contracts import (
    Alternative,
    ClarificationQuestion,
    Evidence,
    ParseResult,
    PlanResult,
    Route,
    Station,
    TripRequest,
    Vehicle,
)
from .data import DataStore
from .explain.grounded import GroundedLLMExplainer
from .explain.templates import TemplateExplainer
from .handoff.approval import ApprovalGate
from .handoff.maps_url import GoogleMapsHandoff
from .nlu.clarification import TemplateClarifier, merge_answer
from .nlu.llm_parser import LLMParser
from .nlu.rules_parser import RulesParser
from .nlu.spacy_parser import SpacyParser
from .planning.filters import DefaultHardConstraintFilter
from .planning.planner import ItineraryPlanner
from .planning.relaxation import MinCostRelaxer
from .planning.result_evidence import collect_shown_evidence
from .planning.route_cache import OSRMRouteCache
from .planning.route_measurement import (
    GeometricRouteMeasurer,
    ItineraryRouteMeasurer,
    OSRMRouteMeasurer,
    TemporaryFailureFallbackMeasurer,
)
from .planning.routing import (
    CachedRouter,
    CachingOSRMRouter,
    OSRMRouter,
    RouteNotCached,
    TemporaryFailureDetourMeasurer,
)
from .planning.verifier import CompleteItineraryVerifier
from .ranking.cost import validate_amenity_credit_policy
from .ranking.logreg_ranker import LogRegRanker
from .ranking.tradeoffs import TradeoffSelector
from .ranking.weighted_ranker import WeightedRanker
from .retrieval.corridor import CorridorRetriever
from .retrieval.embedding_matcher import EmbeddingMatcher
from .retrieval.kg.enrich import KGEnricher
from .retrieval.tfidf_matcher import TfidfMatcher


def _build_router(
    config: dict[str, Any],
    store: DataStore,
) -> CachedRouter | CachingOSRMRouter:
    """Build the routing implementation selected by project configuration.

    Cached mode uses deterministic route fixtures. OSRM mode wraps the strict
    live client with local cache-first routing. The configuration stores an
    environment-variable name instead of embedding an OSRM URL in source code.
    """

    routing_config = config["routing"]
    routing_mode = routing_config["mode"]

    if routing_mode == "cache":
        return CachedRouter(
            store,
            config["energy"],
        )

    if routing_mode == "osrm":
        base_url_environment_variable = routing_config.get("osrm_base_url_env")

        if not base_url_environment_variable:
            raise ValueError(
                "OSRM routing requires the "
                "'routing.osrm_base_url_env' configuration field"
            )

        osrm_base_url = os.environ.get(base_url_environment_variable)

        if not osrm_base_url:
            raise ValueError(
                "OSRM routing requires environment variable "
                f"{base_url_environment_variable!r}"
            )

        live_osrm_router = OSRMRouter(
            base_url=osrm_base_url,
        )

        # Cache files are generated runtime data and are excluded by
        # .gitignore. Tests may override this location with a temporary
        # directory so they never write runtime data into the repository.
        cache_directory_setting = routing_config.get(
            "osrm_cache_dir",
            "data/cache/osrm",
        )
        cache_directory = repo_path(cache_directory_setting)

        return CachingOSRMRouter(
            live_router=live_osrm_router,
            route_cache=OSRMRouteCache(cache_directory),
        )

    raise ValueError(
        f"unsupported routing mode {routing_mode!r}; " "expected 'cache' or 'osrm'"
    )


def _build_route_measurer(
    router: CachedRouter | CachingOSRMRouter,
    energy_config: dict[str, Any],
) -> ItineraryRouteMeasurer:
    """Build one strategy without sharing planner/verifier policy state."""

    if isinstance(router, CachingOSRMRouter):
        return TemporaryFailureFallbackMeasurer(
            primary_measurer=OSRMRouteMeasurer(router),
            fallback_measurer=GeometricRouteMeasurer(energy_config),
        )

    return GeometricRouteMeasurer(energy_config)


MAX_FAILED_CLARIFICATION_ANSWERS = 2


@dataclass
class _PendingClarification:
    parse: ParseResult
    question: ClarificationQuestion
    failed_answers: int = 0


class Pipeline:
    def __init__(self, cfg: dict[str, Any], store: DataStore) -> None:
        comp = cfg["components"]
        tfidf_credit_config = cfg.get("ranking", {}).get("tfidf_credit")

        if (
            tfidf_credit_config is not None
            and comp["matcher"] != "tfidf"
        ):
            raise ValueError(
                "ranking.tfidf_credit is supported only with the TF-IDF matcher"
            )

        validate_amenity_credit_policy(tfidf_credit_config)

        self.cfg, self.store = cfg, store
        self.name = cfg["name"]
        self.parser = {
            "rules": lambda: RulesParser(store),
            "spacy": lambda: SpacyParser(store),
            "llm": lambda: LLMParser(store, cfg.get("llm", {})),
        }[comp["parser"]]()
        self.clarifier = (
            TemplateClarifier(store) if comp["incomplete_request"] == "clarify" else None
        )
        self.router = _build_router(
            cfg,
            store,
        )
        self.detour_measurer = (
            TemporaryFailureDetourMeasurer(
                primary_measurer=self.router,
                fallback_measurer=CachedRouter(
                    store,
                    cfg["energy"],
                ),
            )
            if isinstance(self.router, CachingOSRMRouter)
            else self.router
        )
        r = cfg["retrieval"]
        self.retriever = CorridorRetriever(
            store,
            r["corridor_buffer_km"],
            r["amenity_radius_m"],
            r["max_candidates"],
            usable=self._station_usable,
            per_bin=r.get("max_usable_per_stretch"),
            required_extra_per_bin=r.get("max_required_extra_per_stretch"),
        )
        self.enricher = (
            KGEnricher(store, cfg.get("kg", {}))
            if comp["retriever"] == "corridor+kg"
            else None
        )
        self.matcher = {
            "tfidf": lambda: TfidfMatcher(store),
            "sbert": lambda: EmbeddingMatcher(
                store,
                r["sbert_model"],
                revision=r.get("sbert_revision"),
                device=r.get("sbert_device", "cpu"),
                cache_dir=repo_path(r.get("sbert_cache_dir", "data/cache/sbert")),
            ),
        }[comp["matcher"]]()
        self.filter = DefaultHardConstraintFilter()
        self.planner = ItineraryPlanner(
            cfg["energy"],
            route_measurer=_build_route_measurer(
                self.router,
                cfg["energy"],
            ),
        )
        self.verifier = CompleteItineraryVerifier(
            store,
            cfg["energy"],
            route_measurer=_build_route_measurer(
                self.router,
                cfg["energy"],
            ),
            amenity_radius_m=r["amenity_radius_m"],
        )
        self.relaxer = MinCostRelaxer(cfg["relaxation"])
        tradeoffs_config = cfg["tradeoffs"]

        self.ranker = {
            "logreg": lambda: LogRegRanker(
                tradeoffs_config,
                amenity_credit_config=tfidf_credit_config,
            ),
            "weighted": lambda: WeightedRanker(
                tradeoffs_config,
                amenity_credit_config=tfidf_credit_config,
            ),
            "weighted+evidence": lambda: WeightedRanker(
                tradeoffs_config,
                use_evidence=True,
                amenity_credit_config=tfidf_credit_config,
            ),
        }[comp["ranker"]]()

        self.selector = TradeoffSelector(
            tradeoffs_config,
            amenity_credit_config=tfidf_credit_config,
        )
        self.explainer = (
            GroundedLLMExplainer(store, cfg.get("llm", {}))
            if comp["explainer"] == "grounded_llm"
            else TemplateExplainer(store, comp.get("provenance_labels", False))
        )
        self.handoff = GoogleMapsHandoff(store, cfg["handoff"]["max_waypoints"])
        self.gate = ApprovalGate()
        self._routes: dict[str, Route] = {}
        self._pending: dict[str, _PendingClarification] = {}

    def _station_usable(self, station: Station, request: TripRequest) -> bool:
        """Station-level hard constraints for retrieval's capped selection (#106): only stations
        this request's vehicle can stop at compete for the candidate slots. Same checks as the
        filter's, so a station counted usable here can still only be rejected for its detour."""
        if not request.vehicle_id or request.vehicle_id not in self.store.vehicles:
            return True  # no vehicle to check against: every station competes, as before
        vehicle = self.store.vehicle(request.vehicle_id)
        return self.filter.station_rejection(station, request, vehicle) is None

    # ------------------------------------------------------------------ plan
    def run(self, text: str, request_id: str | None = None) -> PlanResult:
        rid = request_id or uuid.uuid4().hex[:8]
        # A new run with the same ID replaces any abandoned interactive session.
        self._pending.pop(rid, None)
        timings: dict[str, float] = {}
        t0 = time.perf_counter()

        def lap(name: str) -> None:
            nonlocal t0
            now = time.perf_counter()
            timings[name] = round((now - t0) * 1000, 2)
            t0 = now

        parse = self.parser.parse(text, rid)
        lap("parse")
        req = parse.request
        result = PlanResult(
            request_id=rid,
            config=self.name,
            status="ok",
            request=req,
            parser=parse.parser,
            fallback_reason=parse.fallback_reason,
            timings_ms=timings,
        )
        # PlanResult validation stores a copy of the dict, so the later laps must write into the
        # result's own dict; otherwise only "parse" reaches the saved result (#125).
        timings = result.timings_ms

        if parse.needs_input:
            if self.clarifier:
                question = self.clarifier.question_for(parse)
                self._pending[rid] = _PendingClarification(parse=parse, question=question)
                result.status, result.clarification = "needs_clarification", question
            else:
                result.status = "rejected_incomplete"
                result.notes = parse.missing_fields + [
                    f"ambiguous {k}" for k in parse.ambiguous_fields
                ]
            return self._finish(result)

        return self.plan_request(req, result, lap)

    def continue_clarification(self, request_id: str, answer: str) -> PlanResult:
        """Apply one answer and continue Config C planning when the request is complete."""
        if self.clarifier is None or request_id not in self._pending:
            raise KeyError(f"no pending clarification for request_id {request_id!r}")

        pending = self._pending[request_id]
        merged = merge_answer(pending.parse, pending.question, answer, self.store)
        answer_accepted = merged.request != pending.parse.request
        if not answer_accepted:
            pending.failed_answers += 1
            if pending.failed_answers >= MAX_FAILED_CLARIFICATION_ANSWERS:
                del self._pending[request_id]
                rejected = PlanResult(
                    request_id=request_id,
                    config=self.name,
                    status="rejected_incomplete",
                    request=merged.request,
                    parser=pending.parse.parser,
                    fallback_reason=pending.parse.fallback_reason,
                    notes=merged.missing_fields + [
                        f"ambiguous {field}" for field in merged.ambiguous_fields
                    ],
                )
                return self._finish(rejected)
        else:
            pending.failed_answers = 0

        if merged.needs_input:
            next_question = self.clarifier.question_for(merged)
            self._pending[request_id] = _PendingClarification(
                parse=merged,
                question=next_question,
                failed_answers=pending.failed_answers,
            )
            result = PlanResult(
                request_id=request_id,
                config=self.name,
                status="needs_clarification",
                request=merged.request,
                clarification=next_question,
                parser=pending.parse.parser,
                fallback_reason=pending.parse.fallback_reason,
                notes=[
                    f"clarified {pending.question.field} from answer: {answer!r}"
                ] if answer_accepted else [],
            )
            return self._finish(result)

        del self._pending[request_id]
        result = PlanResult(
            request_id=request_id,
            config=self.name,
            status="ok",
            request=merged.request,
            parser=pending.parse.parser,
            fallback_reason=pending.parse.fallback_reason,
            notes=[f"clarified {pending.question.field} from answer: {answer!r}"],
        )
        return self.plan_request(merged.request, result)

    def _solve_request(
        self,
        request: TripRequest,
        vehicle: Vehicle,
        route: Route,
        lap=lambda _name: None,
    ) -> tuple[list[Alternative], list[str], list[Evidence]]:
        """Return alternatives, rejection notes, and their displayed evidence.

        This is the shared solving path for both the original request and,
        later, each request modification proposed by the relaxer. Keeping the
        full sequence here prevents normal and relaxed requests from being
        evaluated by different planning rules.
        """

        candidates = self.retriever.candidates(route, request)

        reset_detour_state = getattr(
            self.detour_measurer,
            "reset",
            None,
        )
        if reset_detour_state is not None:
            reset_detour_state()

        # Add request-specific amenity scores and route detours before applying
        # hard constraints. A relaxed request may contain different amenities
        # or a different maximum detour, so these values must be reconsidered.
        for candidate in candidates:
            for nearby_amenity in candidate.amenities:
                for preference in request.amenities:
                    nearby_amenity.match_scores[preference.key] = self.matcher.score(
                        preference,
                        nearby_amenity.amenity,
                    )

            candidate.detour_min_est = self.detour_measurer.detour_min(
                route,
                candidate,
            )

        if self.enricher:
            candidates = self.enricher.enrich(
                candidates,
                request,
            )

        lap("retrieve")

        compatible_candidates, rejected_candidates = self.filter.apply(
            candidates,
            request,
            vehicle,
        )
        planning_notes = [
            f"skipped {candidate.station.station_id}: {reason}"
            for candidate, reason in rejected_candidates
        ]
        detour_warning = getattr(
            self.detour_measurer,
            "warning",
            None,
        )
        if detour_warning is not None:
            planning_notes.append(detour_warning)

        itineraries = self.planner.plan(
            request,
            vehicle,
            route,
            compatible_candidates,
        )
        planning_notes.extend(self.planner.measurement_warnings)
        verified_itineraries = [
            itinerary
            for itinerary in itineraries
            if self.verifier.verify(
                itinerary,
                request,
                vehicle,
                route,
            ).ok
        ]

        lap("plan+verify")

        if not verified_itineraries:
            return [], planning_notes, []

        # Config C's weighted ranker exposes an evidence-aware capability.
        # Configs A/B, and the C-without-KG ablation, keep the standard Ranker
        # interface and therefore receive no evidence credit.
        rank_with_evidence = getattr(
            self.ranker,
            "rank_with_evidence",
            None,
        )

        has_candidate_evidence = any(
            candidate.evidence
            for candidate in candidates
        )

        evidence_ranking_available = (
            self.enricher is not None
            and rank_with_evidence is not None
        )

        if evidence_ranking_available and has_candidate_evidence:
            ranked_itineraries = rank_with_evidence(
                verified_itineraries,
                request,
                candidates,
            )
            planning_notes.append("evidence ranking: on")
        else:
            ranked_itineraries = self.ranker.rank(
                verified_itineraries,
                request,
            )

            if evidence_ranking_available:
                planning_notes.append(
                    "evidence ranking: off "
                    "(no KG evidence on candidates)"
                )

        alternatives = self.selector.select(
            ranked_itineraries,
            request,
        )
        selected_evidence = collect_shown_evidence(
            alternatives,
            candidates,
        )

        lap("rank")

        return alternatives, planning_notes, selected_evidence

    def plan_request(
        self, req: TripRequest, result: PlanResult, lap=lambda _n: None
    ) -> PlanResult:
        vehicle = self.store.vehicle(req.vehicle_id)
        try:
            route = self.router.route(req.origin, req.destination)
        except RouteNotCached as e:
            result.status, result.notes = "error", [str(e)]
            return self._finish(result)
        self._routes[req.request_id] = route
        lap("route")

        (
            result.alternatives,
            planning_notes,
            result.evidence,
        ) = self._solve_request(
            req,
            vehicle,
            route,
            lap,
        )
        result.notes.extend(planning_notes)

        if not result.alternatives:
            result.status = "infeasible"
            successful_relaxation_evidence: list[Evidence] = []

            def solve_relaxed_request(
                relaxed_request: TripRequest,
            ) -> list[Alternative]:
                """Try one proposed relaxation through the normal solve path.

                Rejected-station notes from intermediate attempts are intentionally
                discarded. The driver should see the original failure and the
                cheapest successful relaxation, not diagnostics from every search
                attempt.
                """

                nonlocal successful_relaxation_evidence

                (
                    alternatives,
                    _planning_notes,
                    selected_evidence,
                ) = self._solve_request(
                    relaxed_request,
                    vehicle,
                    route,
                )
                if alternatives:
                    # MinCostRelaxer stops at the first feasible attempt. Only
                    # that attempt is shown, so failed attempts cannot leak
                    # their candidate evidence into the final result.
                    successful_relaxation_evidence = selected_evidence
                return alternatives

            result.relaxation = self.relaxer.find(
                req,
                solve_relaxed_request,
            )
            if result.relaxation is not None:
                result.evidence = successful_relaxation_evidence
            return self._finish(result)

        if getattr(self.ranker, "fallback_used", False):
            result.notes.append(
                "logreg ranker not trained yet -- fell back to weighted cost"
            )

        # Reverify the selected recommendation so the returned report and any
        # measurement warning describe the plan the driver will actually see.
        result.verification = self.verifier.verify(
            result.alternatives[0].itinerary,
            req,
            vehicle,
            route,
        )

        route_measurement_warning = getattr(
            self.verifier.route_measurer,
            "warning",
            None,
        )

        if (
            route_measurement_warning
            and route_measurement_warning not in result.notes
        ):
            result.notes.append(route_measurement_warning)

        return self._finish(result)

    def _finish(self, result: PlanResult) -> PlanResult:
        result.explanation, result.claims = self.explainer.explain(result)
        return result

    # ------------------------------------------------------------------ handoff
    def approve(self, result: PlanResult, choice: int = 0) -> PlanResult:
        """Call ONLY after the user explicitly approves. Builds Maps URL(s) for the chosen option."""
        if result.status != "ok":
            raise ValueError("nothing to hand off")
        it = result.alternatives[choice].itinerary
        urls = self.handoff.build(it, self._routes[result.request_id])
        self.gate.record(result.request_id, approved=True, n_urls=len(urls))
        return result.model_copy(update={"handoff_urls": urls, "approved": True})


def build_pipeline(cfg: dict[str, Any], store: DataStore | None = None) -> Pipeline:
    return Pipeline(cfg, store or DataStore.from_config(cfg))
