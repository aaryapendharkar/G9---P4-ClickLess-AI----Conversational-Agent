"""Configurations B/C parser: grounded JSON extraction through Voyager. Owner: Deepti.

The model may suggest strings and preferences, but the datastore remains authoritative for place
coordinates and vehicle ids. Missing or ambiguous safety-critical fields are preserved as such;
this parser never fills them with a default.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
from pathlib import Path
from typing import Any

import requests
from pydantic import ValidationError

from ..config import repo_path
from ..contracts import AmenityCategory, AmenityPreference, Connector, ParseResult, TripRequest
from .connector_normalization import normalize_connector
from .priority_phrases import detect_priority_keys, detect_profile, detect_weight_overrides
from .rules_parser import RulesParser
from .voyager_client import chat

_LOG = logging.getLogger(__name__)
_PROMPT_PATH = Path(__file__).with_name("prompts") / "extract_v2.txt"
_ALLOWED_FIELDS = {
    "origin", "destination", "vehicle", "start_soc_pct", "arrival_soc_pct_min",
    "max_detour_min", "min_power_kw", "amenities", "connectors",
}
_ALLOWED_AMENITY_FIELDS = {"category", "phrase", "wheelchair_required", "important"}
_NUMERIC_RANGES = {
    "start_soc_pct": (0.0, 100.0),
    "arrival_soc_pct_min": (0.0, 100.0),
    "max_detour_min": (0.0, math.inf),
    "min_power_kw": (0.0, math.inf),
}
_CONNECTOR_MENTIONS = (
    (Connector.CCS1, re.compile(r"\b(?:ccs(?:\s*1)?|ccs\s+combo\s*1|combo\s*1|j1772\s+combo)\b", re.I)),
    (Connector.NACS, re.compile(r"\b(?:nacs|tesla\s+(?:plug|connector))\b", re.I)),
    (Connector.CHADEMO, re.compile(r"\bchademo\b", re.I)),
    (Connector.J1772, re.compile(r"\bj1772\b(?!\s+combo)", re.I)),
)

_EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "origin": {"type": ["string", "null"]},
        "destination": {"type": ["string", "null"]},
        "vehicle": {"type": ["string", "null"]},
        "start_soc_pct": {"type": ["number", "null"]},
        "arrival_soc_pct_min": {"type": ["number", "null"]},
        "max_detour_min": {"type": ["number", "null"]},
        "min_power_kw": {"type": ["number", "null"]},
        "amenities": {"type": "array", "items": {"type": "object"}},
        "connectors": {"type": "array", "items": {"type": "string"}},
    },
    "additionalProperties": False,
}


def _json_object(raw_response: str) -> dict[str, Any]:
    """Accept JSON-only output plus a fenced JSON response, rejecting other text."""
    if not isinstance(raw_response, str):
        raise ExtractionValidationError("LLM response must be a string")
    cleaned_response = raw_response.strip()
    fenced_match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", cleaned_response, re.DOTALL | re.IGNORECASE)
    if fenced_match:
        cleaned_response = fenced_match.group(1)
    parsed_response = json.loads(cleaned_response)
    if not isinstance(parsed_response, dict):
        raise ExtractionValidationError("LLM response must be a JSON object")
    return parsed_response


def _normalize_connector(value: str) -> Connector:
    """Map common driver/model phrases to the canonical connector enum."""
    try:
        return normalize_connector(value)
    except ValueError as error:
        raise ExtractionValidationError(str(error)) from error


def _explicitly_mentioned_connectors(text: str) -> set[Connector]:
    """Return connectors named by the driver, never inferred from vehicle or power."""
    return {connector for connector, pattern in _CONNECTOR_MENTIONS if pattern.search(text)}


def _validate_extraction(extracted: dict[str, Any]) -> None:
    """Reject malformed model output before it can enter the shared request contract."""
    unknown_fields = set(extracted) - _ALLOWED_FIELDS
    if unknown_fields:
        raise ExtractionValidationError(f"unsupported extraction fields: {sorted(unknown_fields)}")

    for field_name, (minimum, maximum) in _NUMERIC_RANGES.items():
        value = extracted.get(field_name)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ExtractionValidationError(f"{field_name} must be a finite number or null")
        if not minimum <= value <= maximum:
            raise ExtractionValidationError(f"{field_name} is outside its allowed range")

    for field_name in ("origin", "destination", "vehicle"):
        value = extracted.get(field_name)
        if value is not None and not isinstance(value, str):
            raise ExtractionValidationError(f"{field_name} must be a string or null")

    connectors = extracted.get("connectors", [])
    if not isinstance(connectors, list) or any(not isinstance(value, str) for value in connectors):
        raise ExtractionValidationError("connectors must be a list of strings")
    for connector in connectors:
        _normalize_connector(connector)

    amenities = extracted.get("amenities", [])
    if not isinstance(amenities, list):
        raise ExtractionValidationError("amenities must be a list")
    valid_categories = {category.value for category in AmenityCategory}
    for amenity in amenities:
        if not isinstance(amenity, dict) or set(amenity) - _ALLOWED_AMENITY_FIELDS:
            raise ExtractionValidationError("amenity has an unsupported shape")
        category_value = amenity.get("category", "other")
        if not isinstance(category_value, str) or category_value.lower() not in valid_categories:
            raise ExtractionValidationError(f"unsupported amenity category: {category_value}")
        phrase = amenity.get("phrase", category_value)
        if not isinstance(phrase, str):
            raise ExtractionValidationError("amenity phrase must be a string")
        for boolean_field in ("wheelchair_required", "important"):
            if boolean_field in amenity and not isinstance(amenity[boolean_field], bool):
                raise ExtractionValidationError(f"amenity {boolean_field} must be boolean")


MAX_FALLBACK_REASON_LENGTH = 500


def _bounded_reason(reason: str) -> str:
    """Keep diagnostics useful without storing unbounded provider messages in results."""
    if len(reason) <= MAX_FALLBACK_REASON_LENGTH:
        return reason
    return reason[: MAX_FALLBACK_REASON_LENGTH - 3] + "..."


class ExtractionValidationError(ValueError):
    """Model output failed the extraction schema or field validation."""


class LLMParser:
    name = "llm"

    def __init__(self, store, llm_cfg: dict[str, Any]) -> None:
        self.store = store
        self.llm_cfg = llm_cfg

    def _messages(self, text: str, repair_error: str | None = None) -> list[dict[str, str]]:
        repair_instruction = (
            f"Your previous response failed validation: {repair_error}. Return corrected JSON only."
            if repair_error else ""
        )
        try:
            prompt_template = _PROMPT_PATH.read_text()
        except OSError:
            _LOG.warning("Versioned extraction prompt is unavailable: %s", _PROMPT_PATH)
            prompt_template = "Return JSON only matching this schema: {schema}. Use null when absent."
        system_message = prompt_template.replace(
            "{schema}", json.dumps(_EXTRACTION_SCHEMA, separators=(",", ":"))
        )
        user_message = f"Request: {text}\n{repair_instruction}".strip()
        return [{"role": "system", "content": system_message}, {"role": "user", "content": user_message}]

    def _call(self, text: str, repair_error: str | None = None) -> str:
        model_env = self.llm_cfg.get("model_env", "VOYAGER_MODEL")
        model_name = self.llm_cfg.get("model")
        if not model_name or model_name == "CHANGE_ME":
            model_name = os.environ.get(model_env)
        if not model_name:
            raise RuntimeError(f"LLM model is not configured; set llm.model or {model_env}")
        return chat(
            self._messages(text, repair_error),
            model=model_name,
            temperature=float(self.llm_cfg.get("temperature", 0.0)),
            timeout_s=float(self.llm_cfg.get("timeout_s", 60.0)),
            base_url_env=self.llm_cfg.get("base_url_env", "VOYAGER_BASE_URL"),
            api_key_env=self.llm_cfg.get("api_key_env", "VOYAGER_API_KEY"),
            think=bool(self.llm_cfg.get("think", False)),
        )

    def _log_raw(self, request_id: str, raw_response: str) -> None:
        log_directory = repo_path("results/llm_logs")
        try:
            log_directory.mkdir(parents=True, exist_ok=True)
            (log_directory / f"{request_id}.json").write_text(
                json.dumps({"request_id": request_id, "parser": self.name, "raw_response": raw_response})
            )
        except OSError:
            _LOG.warning("Could not write LLM extraction log", exc_info=True)

    def _fallback(self, text: str, request_id: str, reason: str) -> ParseResult:
        """Keep the app usable offline while making the fallback visible to evaluation and UI."""
        deterministic_result = RulesParser(self.store).parse(text, request_id)
        return deterministic_result.model_copy(
            update={"parser": "rules_fallback", "fallback_reason": _bounded_reason(reason)}
        )

    def _ground(self, extracted: dict[str, Any], text: str, request_id: str) -> ParseResult:
        _validate_extraction(extracted)
        origin_text = extracted.get("origin")
        destination_text = extracted.get("destination")
        vehicle_text = extracted.get("vehicle")
        explicitly_mentioned_connectors = _explicitly_mentioned_connectors(text)
        connector_overrides = list(
            dict.fromkeys(
                normalized
                for value in extracted.get("connectors", [])
                if (normalized := _normalize_connector(value)) in explicitly_mentioned_connectors
            )
        )
        request = TripRequest(
            request_id=request_id,
            raw_text=text,
            origin=self.store.geocode(origin_text) if isinstance(origin_text, str) and origin_text.strip() else None,
            destination=(
                self.store.geocode(destination_text)
                if isinstance(destination_text, str) and destination_text.strip()
                else None
            ),
            start_soc_pct=extracted.get("start_soc_pct"),
            arrival_soc_pct_min=extracted.get("arrival_soc_pct_min"),
            max_detour_min=extracted.get("max_detour_min"),
            min_power_kw=extracted.get("min_power_kw"),
            connectors_override=connector_overrides or None,
            tradeoff_profile=detect_profile(text),
            weight_overrides=detect_weight_overrides(text),
        )
        # The whole request is searched for a model year too: the extraction may drop "2022" from
        # "2022 Ioniq 5", and a stated non-curated year must never resolve (ADR 0023).
        year_conflict = self.store.model_year_conflict(text)
        if year_conflict is not None:
            _, conflict_options = year_conflict
            matching_vehicles = []
        else:
            matching_vehicles = (
                self.store.find_vehicles(vehicle_text, year_text=f"{vehicle_text} . {text}")
                if isinstance(vehicle_text, str)
                else []
            )
        ambiguous: dict[str, list[str]] = {}
        if year_conflict is not None:
            ambiguous["vehicle_id"] = [vehicle.vehicle_id for vehicle in conflict_options]
        elif len(matching_vehicles) == 1:
            request.vehicle_id = matching_vehicles[0].vehicle_id
        elif len(matching_vehicles) > 1:
            ambiguous["vehicle_id"] = [vehicle.vehicle_id for vehicle in matching_vehicles]

        for amenity_data in extracted.get("amenities", []):
            category = AmenityCategory(amenity_data.get("category", "other").lower())
            request.amenities.append(
                AmenityPreference(
                    category=category,
                    phrase=amenity_data.get("phrase", category.value),
                    wheelchair_required=bool(amenity_data.get("wheelchair_required", False)),
                    priority=("important" if bool(amenity_data.get("important", False)) else "nice_to_have"),
                )
            )

        priority_keys = detect_priority_keys(text)
        for preference in request.amenities:
            if preference.key in priority_keys or preference.category.value in priority_keys:
                preference.priority = "important"
        missing_fields = [field for field in request.missing_safety_critical() if field not in ambiguous]
        if year_conflict is not None and "vehicle_id" not in missing_fields:
            missing_fields.append("vehicle_id")
        return ParseResult(
            request=request,
            missing_fields=missing_fields,
            ambiguous_fields=ambiguous,
            parser=self.name,
        )

    def parse(self, text: str, request_id: str) -> ParseResult:
        raw_response = ""
        validation_error: str | None = None
        fallback_reason = "invalid_output: no response"
        for attempt_number in range(2):
            try:
                raw_response = self._call(text, validation_error)
                self._log_raw(request_id, raw_response)
            except (requests.RequestException, RuntimeError) as error:
                fallback_reason = f"unavailable: {type(error).__name__}: {error}"
                _LOG.warning("LLM extraction unavailable: %s", error)
                break

            try:
                extracted = _json_object(raw_response)
                return self._ground(extracted, text, request_id)
            except (json.JSONDecodeError, ExtractionValidationError, ValidationError) as error:
                fallback_reason = f"invalid_output: attempt {attempt_number + 1}: {error}"
                validation_error = str(error)
                _LOG.warning("LLM extraction attempt %d failed validation: %s", attempt_number + 1, error)

        if raw_response:
            self._log_raw(request_id, raw_response)
        return self._fallback(text, request_id, fallback_reason)
