import pytest

from sortmark.app import build_registry
from sortmark.domain_env import register_env
from sortmark.emissions import (
    classify_noise,
    classify_reading,
    emission_escalation,
    escalation_for,
    exceedance_bp,
    is_breach,
    noise_exceedance_tenths,
    recent_classifications,
    recent_values_milli,
    record_emission,
    record_noise,
    rolling_average_bp,
    rolling_average_milli,
    utilisation_bp,
)
from sortmark.errors import ValidationError
from sortmark.records import create_record
from sortmark.schema_env import ENV_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def env_registry(store: Store) -> SpecRegistry:
    registry = build_registry()
    register_env(registry)
    store.migrate(ENV_MIGRATIONS)
    return registry


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    return int(str(facility["id"]))


def test_classify_reading_bands_exact() -> None:
    # Limit 5000 milli: 80% is 4000, 150% is 7500.
    assert classify_reading(0, 5000) == "compliant"
    assert classify_reading(4000, 5000) == "compliant"
    assert classify_reading(4001, 5000) == "warning"
    assert classify_reading(5000, 5000) == "warning"
    assert classify_reading(5001, 5000) == "breach"
    assert classify_reading(7500, 5000) == "breach"
    assert classify_reading(7501, 5000) == "severe"
    assert classify_reading(20000, 5000) == "severe"


def test_classify_reading_odd_limit_no_floats() -> None:
    # Limit 3: 80% is 2.4, so 2 is compliant and 3 is warning.
    assert classify_reading(2, 3) == "compliant"
    assert classify_reading(3, 3) == "warning"
    assert classify_reading(4, 3) == "breach"  # 133% of limit
    assert classify_reading(5, 3) == "severe"  # 166% of limit
    with pytest.raises(ValidationError):
        classify_reading(-1, 5000)
    with pytest.raises(ValidationError):
        classify_reading(100, 0)


def test_utilisation_and_exceedance_bp() -> None:
    assert utilisation_bp(4000, 5000) == 8000
    assert utilisation_bp(5000, 5000) == 10000
    assert utilisation_bp(7500, 5000) == 15000
    assert utilisation_bp(1, 3) == 3333
    assert exceedance_bp(4000, 5000) == 0
    assert exceedance_bp(5000, 5000) == 0
    assert exceedance_bp(6000, 5000) == 2000
    assert exceedance_bp(7500, 5000) == 5000
    assert exceedance_bp(5001, 5000) == 2


def test_rolling_average_exact_half_up() -> None:
    assert rolling_average_milli([1000, 2000, 3000], 3) == 2000
    assert rolling_average_milli([1000, 2000, 3000, 4000], 2) == 3500
    assert rolling_average_milli([1000, 2001], 5) == 1501  # 1500.5 rounds up
    assert rolling_average_milli([1000], 5) == 1000
    assert rolling_average_milli([0, 0, 1], 3) == 0  # 0.333 rounds down
    assert rolling_average_milli([0, 1, 1], 3) == 1  # 0.666 rounds up
    with pytest.raises(ValidationError):
        rolling_average_milli([], 3)
    with pytest.raises(ValidationError):
        rolling_average_milli([100], 0)
    with pytest.raises(ValidationError):
        rolling_average_milli([100, -1], 2)


def test_rolling_average_bp_against_limit() -> None:
    assert rolling_average_bp([4000, 5000], 5000, 2) == 9000
    assert rolling_average_bp([6000, 6000, 6000], 5000, 3) == 12000
    assert rolling_average_bp([1000, 9000], 5000, 1) == 18000


def test_escalation_rules() -> None:
    calm = escalation_for(["compliant", "warning", "compliant"])
    assert calm.incident_worthy is False
    assert calm.breach_count == 0
    assert calm.reason == "within tolerance"
    two = escalation_for(["breach", "compliant", "breach", "warning"])
    assert two.incident_worthy is False
    assert two.breach_count == 2
    three = escalation_for(["breach", "compliant", "breach", "warning", "breach"])
    assert three.incident_worthy is True
    assert three.breach_count == 3
    assert three.reason == "repeated breaches"
    severe = escalation_for(["compliant", "severe"])
    assert severe.incident_worthy is True
    assert severe.severe_count == 1
    assert severe.reason == "severe reading"


def test_escalation_window_and_unknown_label() -> None:
    # Old breaches fall out of the five-reading window.
    old = escalation_for(["breach", "breach", "breach"] + ["compliant"] * 5)
    assert old.incident_worthy is False
    assert old.considered == 5
    assert escalation_for([]).considered == 0
    assert is_breach("breach") is True
    assert is_breach("severe") is True
    assert is_breach("warning") is False
    with pytest.raises(ValidationError, match="unknown classification"):
        escalation_for(["catastrophic"])


def test_noise_bands_exact() -> None:
    assert noise_exceedance_tenths(685, 700) == 0
    assert noise_exceedance_tenths(700, 700) == 0
    assert noise_exceedance_tenths(731, 700) == 31
    assert classify_noise(669, 700) == "compliant"
    assert classify_noise(670, 700) == "warning"  # within 3 dB under
    assert classify_noise(700, 700) == "warning"
    assert classify_noise(701, 700) == "breach"
    assert classify_noise(730, 700) == "breach"
    assert classify_noise(731, 700) == "severe"  # more than 3 dB over
    with pytest.raises(ValidationError):
        classify_noise(700, 0)


def record_dust(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    code: str,
    value_milli: int,
    measured_on: str,
) -> dict[str, object]:
    return record_emission(
        store,
        registry,
        {
            "code": code,
            "facility_id": facility_id,
            "parameter": "dust",
            "value_milli": value_milli,
            "limit_milli": 5000,
            "source": "stack-a",
            "measured_on": measured_on,
        },
    )


def test_record_emission_classifies(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    reading = record_dust(store, env_registry, facility_id, "EM1", 6000, "2026-12-25")
    assert reading["classification"] == "breach"
    assert reading["status"] == "recorded"
    calm = record_dust(store, env_registry, facility_id, "EM2", 3000, "2026-12-26")
    assert calm["classification"] == "compliant"


def test_escalation_from_stored_readings(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    record_dust(store, env_registry, facility_id, "EM1", 6000, "2026-12-21")
    record_dust(store, env_registry, facility_id, "EM2", 3000, "2026-12-22")
    record_dust(store, env_registry, facility_id, "EM3", 6100, "2026-12-23")
    assert emission_escalation(store, facility_id, "dust").incident_worthy is False
    record_dust(store, env_registry, facility_id, "EM4", 6200, "2026-12-24")
    escalation = emission_escalation(store, facility_id, "dust")
    assert escalation.incident_worthy is True
    assert escalation.breach_count == 3
    assert recent_classifications(store, facility_id, "dust") == [
        "breach",
        "compliant",
        "breach",
        "breach",
    ]
    assert recent_values_milli(store, facility_id, "dust", 2) == [6100, 6200]
    assert rolling_average_milli(recent_values_milli(store, facility_id, "dust", 4), 4) == 5325


def test_record_noise_returns_band(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    reading, band = record_noise(
        store,
        env_registry,
        {
            "code": "NOISE1",
            "facility_id": facility_id,
            "location": "north boundary",
            "decibel_tenths": 745,
            "limit_tenths": 700,
            "period": "night",
            "measured_on": "2026-12-25",
        },
    )
    assert band == "severe"
    assert reading["period"] == "night"
    quiet, quiet_band = record_noise(
        store,
        env_registry,
        {
            "code": "NOISE2",
            "facility_id": facility_id,
            "location": "north boundary",
            "decibel_tenths": 600,
            "measured_on": "2026-12-25",
        },
    )
    assert quiet_band == "compliant"
    assert quiet["limit_tenths"] == 700
