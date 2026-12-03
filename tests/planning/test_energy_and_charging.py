"""Tests for the deterministic energy and charging-time models."""

import pytest

from clickless.contracts import ChargerLevel
from clickless.planning.charging_time import estimate_charge_min
from clickless.planning.energy import energy_kwh, leg_feasible, soc_after


def test_energy_model(store):
    vehicle = store.vehicle("fixture-spark-lr-2025")

    assert energy_kwh(100, vehicle) == pytest.approx(19.0)
    assert soc_after(50, 100, vehicle) == pytest.approx(50 - 100 * 19 / 74)
    assert leg_feasible(50, 100, vehicle, min_end_soc_pct=10)
    assert not leg_feasible(20, 100, vehicle, min_end_soc_pct=10)


def test_charge_time_monotonic(store, cfg_a):
    """More energy takes longer; usable power reduces time up to the car limit."""

    vehicle = store.vehicle("fixture-spark-lr-2025")
    charging_model = cfg_a["energy"]["charging_model"]

    def charge_time(
        power_kw: float,
        start_soc_pct: float,
        target_soc_pct: float,
    ) -> float:
        return estimate_charge_min(
            vehicle,
            power_kw,
            ChargerLevel.DC_FAST,
            start_soc_pct,
            target_soc_pct,
            charging_model,
        )

    assert (
        charge_time(150, 20, 60) < charge_time(150, 20, 80) < charge_time(150, 20, 95)
    )
    assert charge_time(50, 20, 60) > charge_time(150, 20, 60)
    assert charge_time(350, 20, 60) == charge_time(230, 20, 60)
    assert charge_time(150, 60, 60) == 0.0


@pytest.mark.parametrize(
    "charger_level",
    [
        ChargerLevel.DC_FAST,
        ChargerLevel.L2,
        ChargerLevel.L1,
    ],
)
def test_unknown_power_uses_configured_estimate(store, cfg_a, charger_level):
    """Unknown source power uses config without becoming a station fact."""

    vehicle = store.vehicle("fixture-spark-lr-2025")
    charging_model = cfg_a["energy"]["charging_model"]
    configured_power_kw = charging_model["unknown_power_kw"][charger_level.value]

    estimated_with_unknown_power = estimate_charge_min(
        vehicle,
        port_power_kw=None,
        level=charger_level,
        soc_from_pct=20,
        soc_to_pct=40,
        model_cfg=charging_model,
    )
    estimated_with_explicit_power = estimate_charge_min(
        vehicle,
        port_power_kw=configured_power_kw,
        level=charger_level,
        soc_from_pct=20,
        soc_to_pct=40,
        model_cfg=charging_model,
    )

    assert estimated_with_unknown_power == pytest.approx(estimated_with_explicit_power)


def test_l2_charge_time_respects_known_vehicle_ac_limit(store, cfg_a):
    """A high-power L2 port cannot exceed the onboard charger's input rating."""

    vehicle = store.vehicle("fixture-spark-lr-2025")
    limited_vehicle = vehicle.model_copy(update={"max_ac_kw": 11.0})
    charging_model = cfg_a["energy"]["charging_model"]

    limited_charge_min = estimate_charge_min(
        limited_vehicle,
        port_power_kw=19.2,
        level=ChargerLevel.L2,
        soc_from_pct=20,
        soc_to_pct=40,
        model_cfg=charging_model,
    )
    same_power_charge_min = estimate_charge_min(
        limited_vehicle,
        port_power_kw=11.0,
        level=ChargerLevel.L2,
        soc_from_pct=20,
        soc_to_pct=40,
        model_cfg=charging_model,
    )

    assert limited_charge_min == pytest.approx(same_power_charge_min)


def test_l1_power_below_vehicle_ac_limit_is_unchanged(store, cfg_a):
    """The vehicle limit does not reduce a port already below that limit."""

    vehicle = store.vehicle("fixture-spark-lr-2025")
    limited_vehicle = vehicle.model_copy(update={"max_ac_kw": 11.0})
    charging_model = cfg_a["energy"]["charging_model"]

    limited_charge_min = estimate_charge_min(
        limited_vehicle,
        port_power_kw=1.4,
        level=ChargerLevel.L1,
        soc_from_pct=20,
        soc_to_pct=40,
        model_cfg=charging_model,
    )
    unknown_limit_charge_min = estimate_charge_min(
        vehicle,
        port_power_kw=1.4,
        level=ChargerLevel.L1,
        soc_from_pct=20,
        soc_to_pct=40,
        model_cfg=charging_model,
    )

    assert limited_charge_min == pytest.approx(unknown_limit_charge_min)


def test_unknown_vehicle_ac_limit_preserves_existing_estimate(store, cfg_a):
    """Missing vehicle data keeps the deterministic station-power behavior."""

    vehicle = store.vehicle("fixture-spark-lr-2025")
    charging_model = cfg_a["energy"]["charging_model"]

    unknown_limit_charge_min = estimate_charge_min(
        vehicle,
        port_power_kw=19.2,
        level=ChargerLevel.L2,
        soc_from_pct=20,
        soc_to_pct=40,
        model_cfg=charging_model,
    )
    explicit_station_power_charge_min = estimate_charge_min(
        vehicle.model_copy(update={"max_ac_kw": 19.2}),
        port_power_kw=19.2,
        level=ChargerLevel.L2,
        soc_from_pct=20,
        soc_to_pct=40,
        model_cfg=charging_model,
    )

    assert unknown_limit_charge_min == pytest.approx(explicit_station_power_charge_min)


def test_vehicle_ac_limit_does_not_change_dc_fast_charging(store, cfg_a):
    """DC fast charging remains governed only by the existing DC limit."""

    vehicle = store.vehicle("fixture-spark-lr-2025")
    vehicle_with_ac_limit = vehicle.model_copy(update={"max_ac_kw": 1.0})
    charging_model = cfg_a["energy"]["charging_model"]

    original_charge_min = estimate_charge_min(
        vehicle,
        port_power_kw=350.0,
        level=ChargerLevel.DC_FAST,
        soc_from_pct=20,
        soc_to_pct=60,
        model_cfg=charging_model,
    )
    charge_min_with_ac_limit = estimate_charge_min(
        vehicle_with_ac_limit,
        port_power_kw=350.0,
        level=ChargerLevel.DC_FAST,
        soc_from_pct=20,
        soc_to_pct=60,
        model_cfg=charging_model,
    )

    assert charge_min_with_ac_limit == pytest.approx(original_charge_min)
