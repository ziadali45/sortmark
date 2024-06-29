import pytest

from sortmark.app import build_registry
from sortmark.effluent import (
    assess_sample,
    classify_effluent,
    effluent_exceedance_bp,
    overdue_retests,
    record_sample,
    retest_due_on,
    schedule_retest,
)
from sortmark.emission_rules import (
    classify_noise,
    classify_reading,
    escalation_for,
    exceedance_bp,
    is_breach,
    noise_exceedance_tenths,
    rolling_average_bp,
    rolling_average_milli,
    utilisation_bp,
)
from sortmark.emissions import (
    emission_escalation,
    recent_classifications,
    recent_values_milli,
    reclassify_emission,
    record_emission,
    record_noise,
)
from sortmark.env_reports import (
    diversion_summary,
    effluent_by_parameter,
    emission_monthly_average,
    exceedances_by_parameter,
    noise_exceedances,
    permit_conditions_by_category,
    permit_conditions_due,
    residue_by_facility_month,
    residue_by_site_month,
    residue_status_counts,
)
from sortmark.errors import NotFoundError, ValidationError
from sortmark.records import create_record, row_int
from sortmark.schema_env import ENV_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def env_registry(store: Store) -> SpecRegistry:
    registry = build_registry()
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
    result = record_noise(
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
    assert result["band"] == "severe"
    assert result["reading"]["period"] == "night"
    quiet_result = record_noise(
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
    assert quiet_result["band"] == "compliant"
    assert quiet_result["reading"]["limit_tenths"] == 700


def test_classify_effluent_ceiling_bands() -> None:
    # COD limit 125000 milli: marginal above 90% (112500).
    assert classify_effluent("cod", 90000, 125000) == "compliant"
    assert classify_effluent("cod", 112500, 125000) == "compliant"
    assert classify_effluent("cod", 112501, 125000) == "marginal"
    assert classify_effluent("cod", 125000, 125000) == "marginal"
    assert classify_effluent("cod", 125001, 125000) == "noncompliant"
    with pytest.raises(ValidationError):
        classify_effluent("cod", 100, 0)
    with pytest.raises(ValidationError):
        classify_effluent("cod", -1, 125000)


def test_classify_effluent_ph_band() -> None:
    assert classify_effluent("ph", 7200, 9000) == "compliant"
    assert classify_effluent("ph", 6500, 9000) == "marginal"
    assert classify_effluent("ph", 6800, 9000) == "marginal"
    assert classify_effluent("ph", 6801, 9000) == "compliant"
    assert classify_effluent("ph", 8700, 9000) == "marginal"
    assert classify_effluent("ph", 9000, 9000) == "marginal"
    assert classify_effluent("ph", 6499, 9000) == "noncompliant"
    assert classify_effluent("ph", 9001, 9000) == "noncompliant"


def test_effluent_exceedance_bp() -> None:
    assert effluent_exceedance_bp("cod", 125000, 125000) == 0
    assert effluent_exceedance_bp("cod", 150000, 125000) == 2000
    assert effluent_exceedance_bp("ph", 7200, 9000) == 0
    assert effluent_exceedance_bp("ph", 9900, 9000) == 1000
    assert effluent_exceedance_bp("ph", 5850, 9000) == 1000


def test_retest_due_dates_exact() -> None:
    assert retest_due_on("2026-12-25", "noncompliant") == "2027-01-01"
    assert retest_due_on("2026-12-25", "marginal") == "2027-01-24"
    assert retest_due_on("2026-12-25", "compliant") == ""
    assert retest_due_on("2028-02-24", "noncompliant") == "2028-03-02"  # leap year
    with pytest.raises(ValidationError):
        retest_due_on("2026-12-25", "severe")
    with pytest.raises(ValidationError):
        retest_due_on("25-12-2026", "marginal")


def test_record_sample_assesses_and_schedules(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    sample, classification = record_sample(
        store,
        env_registry,
        {
            "code": "EFF1",
            "facility_id": facility_id,
            "parameter": "cod",
            "value_milli": 150000,
            "limit_milli": 125000,
            "sample_point": "outfall-1",
            "sampled_on": "2026-12-25",
        },
    )
    assert classification == "noncompliant"
    assert sample["status"] == "noncompliant"
    assert sample["retest_due_on"] == "2027-01-01"
    pending = schedule_retest(store, env_registry, int(str(sample["id"])))
    assert pending["status"] == "retest_pending"


def test_marginal_sample_compliant_with_retest(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    sample, classification = record_sample(
        store,
        env_registry,
        {
            "code": "EFF1",
            "facility_id": facility_id,
            "parameter": "ammonia",
            "value_milli": 9500,
            "limit_milli": 10000,
            "sampled_on": "2026-12-25",
        },
    )
    assert classification == "marginal"
    assert sample["status"] == "compliant"
    assert sample["retest_due_on"] == "2027-01-24"
    clean, clean_class = record_sample(
        store,
        env_registry,
        {
            "code": "EFF2",
            "facility_id": facility_id,
            "parameter": "ammonia",
            "value_milli": 4000,
            "limit_milli": 10000,
            "sampled_on": "2026-12-25",
        },
    )
    assert clean_class == "compliant"
    assert clean["retest_due_on"] == ""


def test_assess_existing_sample_and_overdue(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    raw = create_record(
        store,
        env_registry,
        "effluent-sample",
        {
            "code": "EFF1",
            "facility_id": facility_id,
            "parameter": "ph",
            "value_milli": 6100,
            "limit_milli": 9000,
            "sampled_on": "2026-12-20",
        },
    )
    assessed, classification = assess_sample(store, env_registry, int(str(raw["id"])))
    assert classification == "noncompliant"
    assert assessed["retest_due_on"] == "2026-12-27"
    assert overdue_retests(store, "2026-12-27") == []
    overdue = overdue_retests(store, "2026-12-28")
    assert [row["code"] for row in overdue] == ["EFF1"]
    assert overdue[0]["status"] == "noncompliant"


def seed_report_data(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility_id = seed_facility(store, registry)
    party = create_record(
        store, registry, "party", {"code": "TIPCO", "name": "Tip Co", "kind": "supplier"}
    )
    material = create_record(
        store, registry, "material", {"code": "MIXED", "name": "Mixed", "category": "mixed"}
    )
    site = create_record(
        store,
        registry,
        "disposal-site",
        {
            "code": "LANDFILL1",
            "name": "East Landfill",
            "kind": "landfill",
            "party_id": int(str(party["id"])),
        },
    )
    load = create_record(
        store,
        registry,
        "load",
        {
            "code": "LOAD1",
            "facility_id": facility_id,
            "party_id": int(str(party["id"])),
            "material_id": int(str(material["id"])),
            "gross_kg": 54000,
            "tare_kg": 14000,
            "net_kg": 40000,
            "arrived_on": "2026-12-10",
        },
    )
    transition_record(store, registry, "load", row_int(load, "id"), "accepted")
    for code, net_kg, cost_cents, day in (
        ("RES1", 6000, 63000, "2026-12-11"),
        ("RES2", 4000, 42000, "2026-12-20"),
    ):
        residue = create_record(
            store,
            registry,
            "residue-load",
            {
                "code": code,
                "facility_id": facility_id,
                "disposal_site_id": int(str(site["id"])),
                "gross_kg": net_kg + 14000,
                "tare_kg": 14000,
                "net_kg": net_kg,
                "cost_cents": cost_cents,
                "dispatched_on": day,
            },
        )
        transition_record(store, registry, "residue-load", row_int(residue, "id"), "dispatched")
        transition_record(store, registry, "residue-load", row_int(residue, "id"), "accepted")
    return {"facility_id": facility_id, "site_id": int(str(site["id"]))}


def test_residue_reports_exact(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed_report_data(store, env_registry)
    by_site = residue_by_site_month(store)
    assert by_site == [
        {
            "site_code": "LANDFILL1",
            "site_kind": "landfill",
            "month": "2026-12",
            "loads": 2,
            "net_kg": 10000,
            "cost_cents": 105000,
        }
    ]
    by_facility = residue_by_facility_month(store, ids["facility_id"])
    assert by_facility[0]["loads"] == 2
    assert by_facility[0]["net_kg"] == 10000
    assert by_facility[0]["cost_cents_per_tonne"] == 10500
    assert residue_by_facility_month(store, 999) == []
    assert residue_status_counts(store) == [
        {"status": "accepted", "loads": 2, "net_kg": 10000, "cost_cents": 105000}
    ]


def test_diversion_summary_exact(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed_report_data(store, env_registry)
    rows = diversion_summary(store, ids["facility_id"], "2026-12")
    assert rows == [
        {
            "facility_id": ids["facility_id"],
            "month": "2026-12",
            "inbound_kg": 40000,
            "residue_kg": 10000,
            "diversion_bp": 7500,
            "residue_bp": 2500,
        }
    ]
    assert diversion_summary(store, month="2026-11") == []
    with pytest.raises(ValidationError, match="YYYY-MM"):
        diversion_summary(store, month="2026-13")
    with pytest.raises(ValidationError, match="YYYY-MM"):
        diversion_summary(store, month="Dec 2026")


def test_exceedances_by_parameter_exact(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    record_dust(store, env_registry, facility_id, "EM1", 3000, "2026-12-01")
    record_dust(store, env_registry, facility_id, "EM2", 4500, "2026-12-02")
    record_dust(store, env_registry, facility_id, "EM3", 6000, "2026-12-03")
    record_dust(store, env_registry, facility_id, "EM4", 9000, "2026-12-04")
    rows = exceedances_by_parameter(store, facility_id)
    assert rows == [
        {
            "parameter": "dust",
            "readings": 4,
            "compliant": 1,
            "warning": 1,
            "breach": 1,
            "severe": 1,
            "max_value_milli": 9000,
            "avg_value_milli": 5625,
        }
    ]
    monthly = emission_monthly_average(store, facility_id, "dust")
    assert monthly[0]["month"] == "2026-12"
    assert monthly[0]["avg_value_milli"] == 5625
    assert monthly[0]["limit_milli"] == 5000


def test_reclassify_after_limit_change(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    reading = record_dust(store, env_registry, facility_id, "EM1", 4500, "2026-12-01")
    assert reading["classification"] == "warning"
    update_record(
        store, env_registry, "emission-reading", int(str(reading["id"])), {"limit_milli": 4000}
    )
    updated = reclassify_emission(store, env_registry, int(str(reading["id"])))
    assert updated["classification"] == "breach"
    with pytest.raises(NotFoundError, match="not found"):
        reclassify_emission(store, env_registry, 999)


def test_effluent_and_noise_reports(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    for code, value in (("EFF1", 90000), ("EFF2", 150000)):
        record_sample(
            store,
            env_registry,
            {
                "code": code,
                "facility_id": facility_id,
                "parameter": "cod",
                "value_milli": value,
                "limit_milli": 125000,
                "sampled_on": "2026-12-25",
            },
        )
    rows = effluent_by_parameter(store, facility_id)
    assert rows[0]["parameter"] == "cod"
    assert rows[0]["samples"] == 2
    assert rows[0]["compliant"] == 1
    assert rows[0]["noncompliant"] == 1
    assert rows[0]["retests_owed"] == 1
    assert rows[0]["max_value_milli"] == 150000
    for code, tenths in (("NOISE1", 680), ("NOISE2", 745)):
        record_noise(
            store,
            env_registry,
            {
                "code": code,
                "facility_id": facility_id,
                "location": "north boundary",
                "decibel_tenths": tenths,
                "limit_tenths": 700,
                "period": "day",
                "measured_on": "2026-12-25",
            },
        )
    noise = noise_exceedances(store, facility_id)
    assert noise[0]["period"] == "day"
    assert noise[0]["readings"] == 2
    assert noise[0]["exceedances"] == 1
    assert noise[0]["worst_excess_tenths"] == 45
    assert noise[0]["avg_decibel_tenths"] == 712


def test_permit_conditions_due_report(store: Store, env_registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, env_registry)
    for code, due_on, status in (
        ("PC1", "2026-12-20", "overdue"),
        ("PC2", "2027-01-10", "open"),
        ("PC3", "2027-03-01", "open"),
        ("PC4", "2026-12-22", "met"),
    ):
        condition = create_record(
            store,
            env_registry,
            "permit-condition",
            {
                "code": code,
                "facility_id": facility_id,
                "title": f"Condition {code}",
                "category": "emissions",
                "due_on": due_on,
            },
        )
        if status == "overdue":
            transition_record(
                store, env_registry, "permit-condition", row_int(condition, "id"), "due"
            )
            transition_record(
                store, env_registry, "permit-condition", row_int(condition, "id"), "overdue"
            )
        elif status != "open":
            transition_record(
                store, env_registry, "permit-condition", row_int(condition, "id"), status
            )
    due = permit_conditions_due(store, "2026-12-25", within_days=30)
    assert [row["code"] for row in due] == ["PC1", "PC2"]
    assert due[0]["days_until_due"] == -5
    assert due[1]["days_until_due"] == 16
    assert [row["code"] for row in permit_conditions_due(store, "2026-12-25", 0)] == ["PC1"]
    with pytest.raises(ValidationError):
        permit_conditions_due(store, "2026-12-25", within_days=-1)
    by_category = permit_conditions_by_category(store)
    assert by_category == [
        {
            "category": "emissions",
            "conditions": 4,
            "open_count": 2,
            "overdue": 1,
            "met": 1,
            "waived": 0,
        }
    ]
