# ADR 0023: Vehicle model-year disambiguation

- Status: accepted
- Date: 2026-12-04
- Owners: Aarya (vehicle data, matching, labels), Deepti (Config C clarification wording, #223)
- Required approvers: two teammates, including Hriday (planning boundary)
- Approved: Hriday (2026-12-04), Ian (2026-12-04), in PR #222. Deepti (grounding) reviewed it
  after the merge with no changes requested, and completed the Config C wording in #223, which
  closed #188.
- Related: issue #188, ADR 0009 (vehicle table), ADR 0014 (clarification options), ADR 0022

## Context

The curated vehicle table has one model year per vehicle: 2024, or 2023 for the Chevrolet Bolt
EUV and the Rivian R1S. Until now, `DataStore.find_vehicles` matched aliases and ignored any year
in the request. "2022 Ioniq 5", "2019 Tesla Model 3 RWD" and "2025 Kia EV9" all resolved silently
to the 2024 rows. A different model year can have a different battery, charging curve, onboard
charger or adapter support, so the plan would use capabilities the driver's car may not have.

The frozen benchmark is not exposed: all 143 items with a gold vehicle state the curated year,
and the rules-parser vehicle result is unchanged for all 150 items. This is a post-evaluation
change (P3); it does not change published results.

## Decision

**Never silently substitute another model year.** A year written next to a curated vehicle's name
must equal that vehicle's `model_year`.

| Request says | Result |
|---|---|
| curated year ("2024 Ioniq 5") | resolves as before |
| no year ("my Ioniq 5") | resolves as before; the confirmation shows the full label, including the year |
| unavailable year ("2022 Ioniq 5") | **unresolved**: no `vehicle_id` |
| several trims in the stated year ("2024 Model 3") | ambiguous, as before (ask between the trims) |
| make/model not curated | unresolved, as before |

**Configuration boundary** (Hriday, #188):
- Every parser returns the year mismatch as unresolved; none chooses the available year.
- **Configs A and B** have no multi-turn clarification. They reject the request
  (`rejected_incomplete`, note `vehicle_id`), and the user reruns with a supported vehicle.
- **Config C** asks a clarification question and plans only after the user picks a curated
  `vehicle_id` (ADR 0014).
- In every configuration, the rejection or question happens **before retrieval or planning**.
  This already holds for any unresolved safety-critical field (`Pipeline.run` returns before
  `plan_request`), and tests cover it for the year case in A, B and C.

**Where the year is read.** A year from 2010 to 2039 directly before the vehicle name, with at
most two words in between such as the make ("2022 Hyundai Ioniq 5"), or directly after it
("Ioniq 5 2022"). Linking words ("in", "my", "by", "for", ...) break the link, so "trip by 2027 in
my Ioniq 5" has no model year. A wrong reading can only make the request unresolved (ask or
reject), never pick a vehicle. The LLM parser passes the whole request as `year_text`, because its
extraction may drop the year from the vehicle phrase.

**Clarification wording (Deepti, #223).** `TemplateClarifier` uses
`DataStore.model_year_conflict(text)`, which returns the stated year and the curated matches, e.g.
`(2023, [2025 Spark LR])`. Config C then asks "I only have data for <curated vehicle(s)>, not the
<year> model. Plan with the available data, or name another vehicle?" and offers the curated ids as
options. It plans only after the driver picks one (by number or by naming it) or names another
curated vehicle. Repeating the unavailable year, or naming another vehicle with an unavailable
year, re-asks. Small follow-ups are noted on #223: accepting "yes" when one option is offered, and
listing several trims with "or".

**Labels.** The annotation guide (rule 3) records the same rule for future items: a non-curated
year means `vehicle_id` is missing and clarification is required.

## Consequences

- No contract or config change: the unresolved vehicle uses the existing missing-field path.
- A driver with an uncurated year can't plan in A/B, and in C must confirm the curated year's data.
  That is deliberate: a plan built on another year's capabilities could leave them stranded.
- Adding more model years later means adding curated rows (with sources, ADR 0009); the matching
  rule then resolves them automatically.
