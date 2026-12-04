"""DataStore: the single read path for stations / vehicles / amenities / places.

Reads either data/fixtures (synthetic) or data/snapshot (frozen real data); both share one layout.
Owner: Aarya. Everyone else only calls the public methods below.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

from ..config import repo_path
from ..contracts import Amenity, Place, Provenance, Station, Vehicle
from .place_names import place_key

_NEGATION = re.compile(r"\b(not|neither|nor|isn'?t|aren'?t|don'?t|doesn'?t)\b|n't\b")
_LABEL_WORD = re.compile(r"[a-z0-9.]+")
# A model year written next to a vehicle name (ADR 0023): "2022 Ioniq 5", "2022 Hyundai Ioniq 5"
# (up to two words in between, e.g. the make, but not words like "in"/"my"), or "Ioniq 5 2022".
# Years outside 2010-2039 and years elsewhere in the request ("by 2027 in my Ioniq 5") are not
# read as model years.
_LINK_WORDS = r"(?:in|on|by|for|my|our|his|her|their|the|a|an|with|at|from|to|and|or|of|is|was|until|before|after)"
_YEAR_BEFORE = re.compile(r"\b(20[1-3]\d)\s+(?:(?!" + _LINK_WORDS + r"\s)[a-z][\w.'-]*\s+){0,2}$")
_YEAR_AFTER = re.compile(r"^\s+(20[1-3]\d)\b")


def _phrase_spans(text: str, phrase: str) -> list[tuple[int, int]]:
    """Where `phrase` occurs in `text` as whole words ("i4" matches "my i4", not "i40")."""
    pattern = rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])"
    return [m.span() for m in re.finditer(pattern, text)]


def _covered_chars(spans: list[tuple[int, int]]) -> int:
    """Number of text characters covered by the union of `spans`."""
    covered, end = 0, -1
    for a, b in sorted(spans):
        if b > end:
            covered += b - max(a, end)
            end = b
    return covered


def _read_records(path: Path) -> tuple[list[dict[str, Any]] | dict[str, Any], dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    return payload["records"], payload.get("_meta", {})


def _with_default_provenance(rec: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    if "provenance" not in rec and "default_provenance" in meta:
        rec = {**rec, "provenance": meta["default_provenance"]}
    return rec


class DataStore:
    def __init__(
        self,
        stations: list[Station],
        vehicles: list[Vehicle],
        amenities: list[Amenity],
        places: dict[str, tuple[float, float]],
        routes_dir: Path,
    ) -> None:
        for kind, ids in (("station", [s.station_id for s in stations]), ("vehicle", [v.vehicle_id for v in vehicles])):
            dupes = sorted(i for i, n in Counter(ids).items() if n > 1)
            if dupes:  # a dict would silently keep only the last record (PR #26 review question 1)
                raise ValueError(f"duplicate {kind} ids: {dupes[:10]}")
        self.stations = {s.station_id: s for s in stations}
        self.vehicles = {v.vehicle_id: v for v in vehicles}
        self.amenities = amenities
        self.places = places
        self.routes_dir = routes_dir

    # ---------- construction ----------
    @classmethod
    def from_dir(cls, root: str | Path) -> DataStore:
        root = repo_path(root)
        st, st_meta = _read_records(root / "stations.json")
        ve, ve_meta = _read_records(root / "vehicles.json")
        am, am_meta = _read_records(root / "amenities.json")
        pl, _ = _read_records(root / "places.json")
        stations = [Station.model_validate(_with_default_provenance(r, st_meta)) for r in st]
        vehicles = []
        for r in ve:
            prov = r.get("field_provenance") or {}
            if not prov and "default_provenance" in ve_meta:
                default = Provenance.model_validate(ve_meta["default_provenance"])
                prov = {
                    field: default
                    for field in (
                        "usable_kwh",
                        "efficiency_kwh_per_km",
                        "max_dc_kw",
                        "max_ac_kw",
                    )
                    if r.get(field) is not None
                }
            vehicles.append(Vehicle.model_validate({**r, "field_provenance": prov}))
        amenities = [Amenity.model_validate(_with_default_provenance(r, am_meta)) for r in am]
        places = {k.lower(): (v[0], v[1]) for k, v in pl.items()}
        return cls(stations, vehicles, amenities, places, root / "routes")

    @classmethod
    def from_config(cls, cfg: dict[str, Any]) -> DataStore:
        """`data.source` picks the world: `fixtures` (default in configs) or `snapshot`.

        The environment variable CLICKLESS_DATA_SOURCE=fixtures|snapshot overrides the config for
        one run, so the same config A/B/C can be evaluated on either world. A snapshot is loaded
        only if MANIFEST.json exists and every file still matches its hash (issue #32).
        """
        data = cfg["data"]
        source = os.environ.get("CLICKLESS_DATA_SOURCE", "").strip().lower() or data["source"]
        if source == "fixtures":
            return cls.from_dir(data["fixtures_dir"])
        if source != "snapshot":
            raise ValueError(f"data source must be 'fixtures' or 'snapshot', got {source!r}")
        root = repo_path(data["snapshot_dir"])
        if not (root / "MANIFEST.json").is_file():
            raise FileNotFoundError(
                f"no snapshot in {root}: build it (make snapshot-build) or download it; see data/snapshot/README.md"
            )
        from .snapshot import verify_manifest

        changed = verify_manifest(str(root))
        if changed:
            raise ValueError(f"snapshot in {root} does not match MANIFEST.json (missing or changed: {changed})")
        return cls.from_dir(root)

    # ---------- lookups ----------
    def vehicle(self, vehicle_id: str) -> Vehicle:
        return self.vehicles[vehicle_id]

    def station(self, station_id: str) -> Station:
        return self.stations[station_id]

    def vehicle_label(self, vehicle_id: str) -> str:
        """Driver-facing name of a vehicle, e.g. "2024 Tesla Model 3 RWD".

        Use it to *show* vehicle options in a clarification question; keep the vehicle_id itself
        as the machine value in `ParseResult.ambiguous_fields` (ADR 0014). Unknown ids raise
        KeyError, like `vehicle()`.
        """
        v = self.vehicles[vehicle_id]
        return " ".join(str(part) for part in (v.model_year, v.make, v.model, v.variant) if part)

    def find_vehicles(self, text: str, among: list[str] | None = None, year_text: str | None = None) -> list[Vehicle]:
        """Vehicles whose aliases (whole words) cover the most characters of `text`.

        Each vehicle scores the union of the text spans its aliases match, so the variant that
        explains most of the user's words wins: "Tesla Model 3 RWD" -> RWD row ("tesla model 3" +
        "model 3 rwd" cover 17 chars vs 13 for Long Range). "my Model 3" / "my Tesla Model 3" ->
        both Model 3 rows (tie), which callers report as ambiguous. Returns [] when no alias
        matches.

        `among` (optional) limits the search to these vehicle_ids. A clarification answer passes
        the ids it offered as options, so the reply can only pick one of them, never a different
        car (ADR 0014). Ids not in the store are ignored. When aliases do not single out one of
        the offered vehicles, the words that tell the offered labels apart are tried next, so short
        replies such as "the RWD one" or "long range" pick the one option they name; words shared
        by several options ("model 3") or naming several options at once resolve nothing.

        Model year (ADR 0023): a year written next to the matched vehicle name keeps only the
        vehicles of that model year, and none if no curated vehicle has it. "2022 Ioniq 5" when only
        the 2024 Ioniq 5 is curated returns [] (unresolved), so a parser never silently swaps in
        another year's battery and charging data. `model_year_conflict` says which year was asked
        for and which curated years exist. `year_text` (default: `text`) is where the year is
        looked for: a parser that passes only the extracted vehicle phrase passes the whole
        request here, so a year the extraction dropped is still seen.
        """
        found = self._alias_matches(text, among)
        year = self._stated_model_year(year_text if year_text is not None else text, found)
        if year is None:
            return found
        return [v for v in found if v.model_year == year]

    def model_year_conflict(self, text: str, year_text: str | None = None) -> tuple[int, list[Vehicle]] | None:
        """(stated year, curated matches) when the text names a curated vehicle with a model year
        that no matching curated vehicle has: "2022 Ioniq 5" -> (2022, [2024 Ioniq 5]). Else None.
        For the clarification wording (ADR 0023); `find_vehicles` already returns [] for it."""
        found = self._alias_matches(text, None)
        year = self._stated_model_year(year_text if year_text is not None else text, found)
        if year is None or any(v.model_year == year for v in found):
            return None
        return year, found

    def _alias_matches(self, text: str, among: list[str] | None) -> list[Vehicle]:
        low = text.lower()
        if among is not None and _NEGATION.search(low):
            return []  # "not the RWD one": safer to ask again than to pick by the words left over
        if among is None:
            pool = list(self.vehicles.values())
        else:
            pool = [self.vehicles[i] for i in among if i in self.vehicles]
        best: dict[str, int] = {}
        for v in pool:
            spans = [span for a in v.aliases for span in _phrase_spans(low, a)]
            if spans:
                best[v.vehicle_id] = _covered_chars(spans)
        top = max(best.values(), default=0)
        found = [self.vehicles[vid] for vid, n in best.items() if n == top]
        if among is not None and len(found) != 1:
            picked = self._pick_by_distinguishing_words(low, found or pool)
            if picked is not None:
                return [picked]
        return found

    @staticmethod
    def _stated_model_year(text: str, vehicles: list[Vehicle]) -> int | None:
        """The year written next to one of these vehicles' names in `text`, if any."""
        low = text.lower()
        for v in vehicles:
            for alias in v.aliases:
                for start, end in _phrase_spans(low, alias):
                    m = _YEAR_BEFORE.search(low[:start]) or _YEAR_AFTER.match(low[end:])
                    if m:
                        return int(m.group(1))
        return None

    def _pick_by_distinguishing_words(self, low: str, options: list[Vehicle]) -> Vehicle | None:
        """The one option whose label words, unique among `options`, appear in `low`; else None."""
        # e.g. Model 3 LR AWD -> {"2024", "tesla", "model", "3", "long", "range", "awd"}; RWD -> {..., "rwd"}
        words = {v.vehicle_id: set(_LABEL_WORD.findall(self.vehicle_label(v.vehicle_id).lower())) for v in options}
        counts = Counter(w for ws in words.values() for w in ws)
        hits = {
            vid
            for vid, ws in words.items()
            for w in ws
            if counts[w] == 1 and _phrase_spans(low, w)
        }
        return self.vehicles[hits.pop()] if len(hits) == 1 else None

    def geocode(self, text: str) -> Place:
        """Offline gazetteer lookup in `places.json` (fixtures, or the snapshot built by geocode.py).

        Never calls the network and never guesses: a name that is not in the gazetteer, or a bare
        ambiguous name such as "Springfield", comes back unresolved (`lat`/`lon` None), and the
        caller must ask the driver again. The snapshot gazetteer is closed: it holds the benchmark
        origins/destinations ("City, ST" and the bare city when unique), so a clarification answer
        naming another place stays unresolved (ADR 0014). Another spelling of a gazetteer place
        ("Ely, Nevada", "Ely,NV", "Ely, NV, USA" for "ely, nv") resolves to it; see place_names.
        """
        key = text.strip().lower()
        if key not in self.places:
            # Same place, other spelling ("Ely, Nevada" for "ely, nv"): compare normalized keys
            # (place_names.place_key). Spelling only, so the gazetteer stays closed.
            key = self._keys_by_spelling().get(place_key(text), key)
        if key in self.places:
            lat, lon = self.places[key]
            return Place(text=key.title(), lat=lat, lon=lon)  # gazetteer spelling: route cache names use it
        return Place(text=text.strip())

    def _keys_by_spelling(self) -> dict[str, str]:
        """place_key -> gazetteer key, built once. A normalized key shared by gazetteer entries at
        different coordinates is left out, so a normalized lookup never picks between two places."""
        index = getattr(self, "_spelling_index", None)
        if index is None or self._spelling_index_for is not self.places:
            groups: dict[str, list[str]] = {}
            for k in sorted(self.places):
                groups.setdefault(place_key(k), []).append(k)
            index = {
                norm: keys[0]
                for norm, keys in groups.items()
                if len({tuple(self.places[k]) for k in keys}) == 1
            }
            self._spelling_index, self._spelling_index_for = index, self.places
        return index
