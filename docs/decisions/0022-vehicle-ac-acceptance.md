# ADR 0022: Vehicle AC charging acceptance limits

- Status: accepted
- Date: 2026-11-29
- Owners: Hriday (charging-time behavior), Aarya (vehicle data and provenance)
- Required approvers: Aarya, Ian, and one additional teammate for the shared-contract change
- Approved: Deepti (2026-11-29), Ian (2026-12-01), Aarya (2026-12-02), in PR #217
- Related: issue #189, ADR 0009, `configs/energy.yaml`

## Context

A charging port’s `power_kw` describes the maximum power the station can supply. During AC L1 or L2 charging, the vehicle’s onboard charger may accept less power than the station supplies.

The current charging-time model caps DC-fast power using `Vehicle.max_dc_kw`, but it does not apply an equivalent vehicle limit during AC charging. This can produce an optimistic duration estimate for a high-power AC station.

For example, if an L2 station supplies 19.2 kW but the vehicle accepts only 11 kW AC, the estimate must use 11 kW before applying charging efficiency.

The frozen final evaluation predates this decision. Results produced after this change must be identified as post-evaluation and must not replace the published final results.

## Decision

Add the following optional field to the shared `Vehicle` contract:

`max_ac_kw: float | None = None`

`None` means the curated source does not provide a vehicle AC acceptance limit. It must not be interpreted as zero.

For AC L1 and L2 charging with a known vehicle limit:

`accepted_power_kw = min(station_or_fallback_power_kw, vehicle.max_ac_kw)`

`usable_power_kw = accepted_power_kw * ac_efficiency`

DC-fast charging keeps the existing `max_dc_kw` behavior.

The curated vehicle table will add:

- `max_ac_kw`
- `max_ac_source_url`
- `max_ac_source_type`

A non-null `max_ac_kw` requires field-level provenance using the same rules as the existing `max_dc_kw` field.

Because this adds an optional shared-contract field, implementation requires:

- two contract approvals;
- a minor `CONTRACTS_VERSION` bump;
- curated loader and validator support;
- fixture and curated-data updates;
- planner and independent-oracle parity;
- regression tests for L1, L2, known limits and unknown limits.

`max_ac_kw` is the onboard charger’s maximum AC input power rating. It is
measured before applying the charging model’s `ac_efficiency`, so losses are
not counted twice.

When `max_ac_kw` is known:

`accepted_power_kw = min(station_or_fallback_power_kw, vehicle.max_ac_kw)`

When `max_ac_kw` is unknown, the implementation preserves the current
deterministic estimate: it uses the station’s reported power, or the existing
charger-level fallback when station power is unknown, and then applies
`ac_efficiency`. A selected L1/L2 stop must produce a driver-visible note that
the vehicle AC acceptance limit is unknown and the duration estimate may be
optimistic. The system must not present the fallback as a sourced vehicle
rating.

Frozen snapshot-v1 remains unchanged. Because its `vehicles.json` records do
not contain `max_ac_kw`, those records load with `max_ac_kw=None` and follow
the unknown-limit policy. Fixtures and the curated CSV may carry sourced
values for implementation and testing. Using the new curated values in a
snapshot-backed evaluation requires a separately governed snapshot-v2; this
ADR does not modify snapshot-v1 or the published final results.

## Alternatives considered

### Continue using station power without a vehicle limit

Rejected because it can underestimate AC charging duration.

### Apply one universal AC limit to every vehicle

Rejected as the primary model because vehicles have different onboard charger limits. A documented fallback may still be used when a particular vehicle limit is unknown.

### Store the limit only in planning configuration

Rejected because a known AC acceptance limit is a sourced property of a specific vehicle and belongs with the vehicle data and its provenance.

## Consequences

- AC charging estimates become vehicle-aware.
- Existing DC-fast behavior remains unchanged.
- Unknown values remain explicit instead of being invented.
- The shared contract, curated CSV schema, loader, validator, fixtures, planner and independent oracle must change together.
- Published final-evaluation results remain historical and will not be rerun or replaced by this post-evaluation improvement.
