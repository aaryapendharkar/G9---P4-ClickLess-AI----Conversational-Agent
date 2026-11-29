# Double-annotation agreement (#175)

Second annotations (`benchmark/labels/double/`) against the frozen items' original labels.
Built by `scripts/double_annotation_agreement.py`: Cohen's κ and exact agreement for the
categorical decisions, and per-field `gold_request` agreement (exact, and ±2 points for the
two battery fields), compared after the extraction metrics' normalization.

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
| `gold_request.amenities.exact` | 0.897 | 0.875 | 0.857 |
| `gold_request.arrival_soc_pct_min.exact` | 1.000 | 1.000 | 1.000 |
| `gold_request.arrival_soc_pct_min.tolerance` | 1.000 | 1.000 | 1.000 |
| `gold_request.connectors_override.exact` | 0.923 | 0.925 | 0.893 |
| `gold_request.destination.exact` | 0.897 | 0.900 | 0.893 |
| `gold_request.max_detour_min.exact` | 1.000 | 1.000 | 1.000 |
| `gold_request.min_power_kw.exact` | 1.000 | 1.000 | 1.000 |
| `gold_request.origin.exact` | 0.897 | 0.900 | 0.857 |
| `gold_request.start_soc_pct.exact` | 1.000 | 1.000 | 1.000 |
| `gold_request.start_soc_pct.tolerance` | 1.000 | 1.000 | 1.000 |
| `gold_request.tradeoff_profile.exact` | 0.949 | 0.925 | 0.929 |
| `gold_request.vehicle_id.exact` | 0.897 | 0.875 | 0.857 |

## Non-schema `gold_request` keys

Raw, before mapping: **16** non-schema keys in 13 of the 40 second annotations (aarya 0, deepti 5, hriday 1, manas 10). The original labels have none. Field agreement above renames them with this fixed mapping (key names only; a single connector string is wrapped in a list). Values are not rewritten, so `"CCS"` vs `CCS1`, `"CHAdeMO"` vs `CHADEMO` and `fastest_trip` vs `fastest` still count as disagreements.

| non-schema key | schema key | occurrences |
|---|---|---:|
| `arrival_soc_pct` | `arrival_soc_pct_min` | 5 |
| `min_arrival_soc_pct` | `arrival_soc_pct_min` | 3 |
| `min_charger_power_kw` | `min_power_kw` | 1 |
| `connector_type` | `connectors_override` | 3 |
| `required_connector` | `connectors_override` | 1 |
| `optimize_for` | `tradeoff_profile` | 3 |
