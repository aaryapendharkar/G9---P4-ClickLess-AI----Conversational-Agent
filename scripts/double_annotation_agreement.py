"""Inter-annotator agreement on the 40 double-annotated items (#175).

Pairs each second annotation (benchmark/labels/double/<annotator>.jsonl) with the frozen item's
original labels (benchmark/requests/dev + test) and reports Cohen's kappa and exact agreement for
the categorical decisions (src/evaluation/agreement.py). gold_request field agreement is not
reported here yet: some second annotations use non-schema key names (e.g. `arrival_soc_pct` for
`arrival_soc_pct_min`), which would count as disagreements.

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

from evaluation.agreement import cohen_kappa  # noqa: E402

DOUBLE = REPO / "benchmark" / "labels" / "double"
SPLITS = [REPO / "benchmark" / "requests" / s / f"{s}.jsonl" for s in ("dev", "test")]
OUT = REPO / "evaluations" / "final"
# Prior-exposure table in benchmark/labels/double/README.md (#209).
EXPOSED = {"deepti-024": "manas saw part of the item while reviewing #167"}
KAPPA_FIELDS = ("clarification_required", "category")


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

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "double_annotation_agreement.json").write_text(json.dumps(
        {"exposed_excluded": EXPOSED, "items_per_annotator": per_annotator,
         "results": results}, indent=2, default=str) + "\n", encoding="utf-8")

    names = list(results)
    lines = [
        "# Double-annotation agreement (#175)",
        "",
        "Second annotations (`benchmark/labels/double/`) against the frozen items' original labels.",
        "Built by `scripts/double_annotation_agreement.py`: Cohen's κ and exact agreement for the",
        "categorical decisions. `gold_request` field agreement is not reported yet (some second",
        "annotations use non-schema key names, which would count as disagreements).",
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
    (OUT / "double_annotation_agreement.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(OUT / "double_annotation_agreement.md")


if __name__ == "__main__":
    main()
