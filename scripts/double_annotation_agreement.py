"""Inter-annotator agreement on the 40 double-annotated items (#175).

Pairs each second annotation (benchmark/labels/double/<annotator>.jsonl) with the frozen item's
original labels (benchmark/requests/dev + test) and reports Cohen's kappa and exact agreement for
the categorical decisions, and per-field gold_request agreement (src/evaluation/agreement.py).

Some second annotations use non-schema gold_request key names. Before field agreement they are
renamed with the fixed KEY_MAP below (key names only; a scalar given for the list field
`connectors_override` is wrapped in a list). Values are never rewritten, so e.g. "CCS" vs "CCS1"
or "fastest_trip" vs "fastest" still count as disagreements. The raw count of non-schema keys is
reported alongside.

    python scripts/double_annotation_agreement.py      # writes evaluations/final/double_annotation_agreement.{json,md}

Primary: items the second annotator was exposed to before annotating are excluded (rule fixed
before kappa was computed, benchmark/labels/double/README.md, #209). Sensitivity checks: all
items, and without Aarya's items (she disclosed limited AI-assistant use, #213).
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from clickless.contracts import TripRequest  # noqa: E402
from evaluation.agreement import cohen_kappa, field_agreement  # noqa: E402

DOUBLE = REPO / "benchmark" / "labels" / "double"
SPLITS = [REPO / "benchmark" / "requests" / s / f"{s}.jsonl" for s in ("dev", "test")]
OUT = REPO / "evaluations" / "final"
# Prior-exposure table in benchmark/labels/double/README.md (#209).
EXPOSED = {"deepti-024": "manas saw part of the item while reviewing #167"}
KAPPA_FIELDS = ("clarification_required", "category")
SCHEMA_KEYS = set(TripRequest.model_fields) - {"request_id", "raw_text"}
# Non-schema gold_request key -> schema key. Fixed list; every non-schema key found must be here.
KEY_MAP = {
    "arrival_soc_pct": "arrival_soc_pct_min",
    "min_arrival_soc_pct": "arrival_soc_pct_min",
    "min_charger_power_kw": "min_power_kw",
    "connector_type": "connectors_override",
    "required_connector": "connectors_override",
    "optimize_for": "tradeoff_profile",
}
LIST_KEYS = {"connectors_override", "amenities"}
TOLERANCES = {"start_soc_pct": 2.0, "arrival_soc_pct_min": 2.0}


def map_keys(gold: dict) -> tuple[dict, list[str]]:
    """gold_request with KEY_MAP applied, and the non-schema keys it had."""
    raw = [k for k in gold if k not in SCHEMA_KEYS]
    unknown = [k for k in raw if k not in KEY_MAP]
    if unknown:
        raise ValueError(f"non-schema keys without a mapping: {unknown}")
    mapped = {}
    for k, v in gold.items():
        k = KEY_MAP.get(k, k)
        if k in mapped:
            raise ValueError(f"two keys map to {k}")
        mapped[k] = [v] if k in LIST_KEYS and isinstance(v, str) else v
    return mapped, raw


def _jsonl(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(ln) for ln in lines if ln.strip() and not ln.lstrip().startswith("//")]


def load_pairs() -> list[tuple[str, dict, dict]]:
    """(second annotator, original item, second annotation) for every double-annotated item."""
    originals = {r["id"]: r for path in SPLITS for r in _jsonl(path)}
    pairs = []
    for path in sorted(DOUBLE.glob("*.jsonl")):
        for row in _jsonl(path):
            pairs.append((path.stem, originals[row["id"]], row))
    return pairs


def _fmt(x: float) -> str:
    return "n/a" if isinstance(x, float) and math.isnan(x) else f"{x:.3f}"


def agreement(pairs: list[tuple[str, dict, dict]]) -> dict:
    out = {"n": len(pairs), "ids": sorted(o["id"] for _, o, _ in pairs)}
    for f in KAPPA_FIELDS:
        a = [o[f] for _, o, _ in pairs]
        b = [s[f] for _, _, s in pairs]
        out[f"kappa.{f}"] = cohen_kappa(a, b)
        out[f"exact.{f}"] = sum(x == y for x, y in zip(a, b, strict=True)) / len(a)
    out["gold_request"] = field_agreement([o["gold_request"] for _, o, _ in pairs],
                                          [map_keys(s["gold_request"])[0] for _, _, s in pairs], TOLERANCES)
    return out


def main() -> None:
    pairs = load_pairs()
    assert len(pairs) == 40 and len({o["id"] for _, o, _ in pairs}) == 40, len(pairs)
    primary = [p for p in pairs if p[1]["id"] not in EXPOSED]
    variants = {
        "primary (exposed items excluded)": primary,
        "sensitivity: all items": pairs,
        "sensitivity: primary without Aarya's items": [p for p in primary if p[0] != "aarya"],
    }
    results = {name: agreement(v) for name, v in variants.items()}
    per_annotator = {a: sum(p[0] == a for p in pairs) for a in sorted({p[0] for p in pairs})}
    raw_keys = [(a, s["id"], k) for a, o, s in pairs for k in map_keys(s["gold_request"])[1]]
    for _, o, _ in pairs:  # the original labels must already use schema names
        assert not map_keys(o["gold_request"])[1], o["id"]
    unmapped = {
        "total": len(raw_keys),
        "items": len({i for _, i, _ in raw_keys}),
        "by_annotator": {a: sum(r[0] == a for r in raw_keys) for a in per_annotator},
        "by_key": {k: sum(r[2] == k for r in raw_keys) for k in KEY_MAP},
        "occurrences": [{"annotator": a, "id": i, "key": k, "mapped_to": KEY_MAP[k]} for a, i, k in raw_keys],
    }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "double_annotation_agreement.json").write_text(json.dumps(
        {"exposed_excluded": EXPOSED, "key_map": KEY_MAP, "tolerances": TOLERANCES,
         "non_schema_keys": unmapped, "items_per_annotator": per_annotator,
         "results": results}, indent=2, default=str) + "\n", encoding="utf-8")

    names = list(results)
    lines = [
        "# Double-annotation agreement (#175)",
        "",
        "Second annotations (`benchmark/labels/double/`) against the frozen items' original labels.",
        "Built by `scripts/double_annotation_agreement.py`: Cohen's κ and exact agreement for the",
        "categorical decisions, and per-field `gold_request` agreement (exact, and ±2 points for the",
        "two battery fields), compared after the extraction metrics' normalization.",
        "",
        "- **Primary** excludes items the second annotator saw before annotating "
        "(rule fixed before κ was computed, `benchmark/labels/double/README.md`, #209): "
        + ", ".join(f"{k} ({v})" for k, v in EXPOSED.items()) + ".",
        "- **Sensitivity:** all 40 items; and the primary set without Aarya's 11 items. Aarya disclosed "
        "using Claude only to explain the annotation guide with made-up examples and for a format check "
        "(#213); the #175 blind rule says no AI assistants.",
        "- Items per second annotator: " + ", ".join(f"{a} {n}" for a, n in per_annotator.items()) + ".",
        "",
        "| | " + " | ".join(names) + " |",
        "|---|" + "---:|" * len(names),
        "| n items | " + " | ".join(str(results[n]["n"]) for n in names) + " |",
    ]
    for f in KAPPA_FIELDS:
        lines.append(f"| κ `{f}` | " + " | ".join(_fmt(results[n][f"kappa.{f}"]) for n in names) + " |")
        lines.append(f"| exact `{f}` | " + " | ".join(_fmt(results[n][f"exact.{f}"]) for n in names) + " |")
    fields = sorted({k for n in names for k in results[n]["gold_request"] if k != "n"})
    for k in fields:
        lines.append(f"| `gold_request.{k}` | "
                     + " | ".join(_fmt(results[n]["gold_request"].get(k, float("nan"))) for n in names) + " |")
    lines += [
        "",
        "## Non-schema `gold_request` keys",
        "",
        f"Raw, before mapping: **{unmapped['total']}** non-schema keys in {unmapped['items']} of the 40 second "
        "annotations (" + ", ".join(f"{a} {n}" for a, n in unmapped["by_annotator"].items()) + "). The original "
        "labels have none. Field agreement above renames them with this fixed mapping (key names only; a single "
        "connector string is wrapped in a list). Values are not rewritten, so `\"CCS\"` vs `CCS1`, `\"CHAdeMO\"` "
        "vs `CHADEMO` and `fastest_trip` vs `fastest` still count as disagreements.",
        "",
        "| non-schema key | schema key | occurrences |",
        "|---|---|---:|",
    ]
    lines += [f"| `{k}` | `{v}` | {unmapped['by_key'][k]} |" for k, v in KEY_MAP.items()]
    (OUT / "double_annotation_agreement.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(OUT / "double_annotation_agreement.md")


if __name__ == "__main__":
    main()
