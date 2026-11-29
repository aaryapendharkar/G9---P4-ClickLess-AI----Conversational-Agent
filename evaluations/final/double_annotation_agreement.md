# Double-annotation agreement (#175)

Second annotations (`benchmark/labels/double/`) against the frozen items' original labels.
Built by `scripts/double_annotation_agreement.py`: Cohen's κ and exact agreement for the
categorical decisions. `gold_request` field agreement is not reported yet (some second
annotations use non-schema key names, which would count as disagreements).

- **Primary** excludes items the second annotator saw before annotating (rule fixed before κ was computed, `benchmark/labels/double/README.md`, #209): deepti-024 (manas saw part of the item while reviewing #167).
- **Sensitivity:** all 40 items; and the primary set without Aarya's 11 items. Aarya disclosed using Claude only to explain the annotation guide with made-up examples and for a format check (#213); the #175 blind rule says no AI assistants.
- Items per second annotator: aarya 11, deepti 8, hriday 10, manas 11.

| | primary (exposed items excluded) | sensitivity: all items | sensitivity: primary without Aarya's items |
|---|---:|---:|---:|
| n items | 39 | 40 | 28 |
| κ `clarification_required` | 0.804 | 0.805 | 0.711 |
| exact `clarification_required` | 0.949 | 0.950 | 0.929 |
| κ `category` | 0.549 | 0.534 | 0.494 |
| exact `category` | 0.590 | 0.575 | 0.536 |
