import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.cli_contracts import add_contract_commands
from sortmark.contract_reports import (
    apply_price_review,
    bid_rankings,
    committed_vs_delivered,
    complete_milestone,
    contract_status_totals,
    expiring_contracts,
    line_fulfilment,
    milestone_outcomes,
    overdue_milestones,
    party_contract_exposure,
    price_review_history,
    service_credit_totals,
    sweep_contracts,
    tender_pipeline,
    unsigned_amendments,
)
from sortmark.contracts import (
    activate_contract,
    activation_blockers,
    apply_amendment,
    award_tender,
    fulfilment_bp,
    indexed_price_cents,
    price_score_bp,
    record_delivery,
    score_tender_bids,
    service_credit_cents,
    sign_amendment,
    validate_weights,
    weighted_score_bp,
)
from sortmark.domain_contracts import register_contracts
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record
from sortmark.schema_contracts import CONTRACT_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_contracts_specs import seed_base, seed_contract, seed_line, seed_tender


@pytest.fixture()
def registry() -> SpecRegistry:
    reg = build_registry()
    register_contracts(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "contracts.db")
    opened.migrate((*all_migrations(), *CONTRACT_MIGRATIONS))
    yield opened
    opened.close()


def test_validate_weights_exact() -> None:
    assert validate_weights(6000, 2500, 1500) == (6000, 2500, 1500)
    assert validate_weights(10000, 0, 0) == (10000, 0, 0)
    with pytest.raises(ValidationError):
        validate_weights(6000, 2500, 1400)
    with pytest.raises(ValidationError):
        validate_weights(6000, 2500, 1600)
    with pytest.raises(ValidationError):
        validate_weights(-1, 5000, 5001)
    with pytest.raises(ValidationError):
        validate_weights(10001, 0, 0)


def test_price_score_exact_values() -> None:
    assert price_score_bp(12000, 12000) == 10000
    # 12000/13500 = 8888.88... bp, half-up to 8889.
    assert price_score_bp(13500, 12000) == 8889
    assert price_score_bp(24000, 12000) == 5000
    # 10000/30000 = 3333.33... bp, rounds down to 3333.
    assert price_score_bp(30000, 10000) == 3333
    with pytest.raises(ValidationError):
        price_score_bp(0, 12000)
    with pytest.raises(ValidationError):
        price_score_bp(12000, 0)
    with pytest.raises(ValidationError):
        price_score_bp(11000, 12000)


def test_weighted_score_exact_values() -> None:
    weights = (6000, 2500, 1500)
    # Cheapest bid: 10000*.60 + 8000*.25 + 7000*.15 = 9050 exactly.
    assert weighted_score_bp(10000, 8000, 7000, weights) == 9050
    # (8889*6000 + 9000*2500 + 8500*1500) / 10000 = 8858.4 -> 8858.
    assert weighted_score_bp(8889, 9000, 8500, weights) == 8858
    # Half-up once: (5001*5000 + 0 + 0) / 10000 = 2500.5 -> 2501.
    assert weighted_score_bp(5001, 0, 0, (5000, 5000, 0)) == 2501
    with pytest.raises(ValidationError):
        weighted_score_bp(10001, 0, 0, weights)
    with pytest.raises(ValidationError):
        weighted_score_bp(5000, 5000, 5000, (6000, 2500, 1400))


def test_indexed_price_collar_exact() -> None:
    # Rise capped at 300 bp: 13200 * 1.03 = 13596.
    assert indexed_price_cents(13200, 420, cap_bp=300, floor_bp=200) == (300, 13596)
    # Fall floored at 200 bp: 13200 * 0.98 = 12936.
    assert indexed_price_cents(13200, -450, cap_bp=300, floor_bp=200) == (-200, 12936)
    # Inside the collar the movement passes through: 13200 * 1.015.
    assert indexed_price_cents(13200, 150, cap_bp=300, floor_bp=200) == (150, 13398)
    assert indexed_price_cents(13200, 0, cap_bp=300, floor_bp=200) == (0, 13200)
    # 9999 * 1.0333 = 10331.9667, half-up to 10332.
    assert indexed_price_cents(9999, 333, cap_bp=1000, floor_bp=1000) == (333, 10332)
    with pytest.raises(ValidationError):
        indexed_price_cents(-1, 100, cap_bp=300, floor_bp=200)
    with pytest.raises(ValidationError):
        indexed_price_cents(13200, 100, cap_bp=10001, floor_bp=200)


def test_service_credit_exact_values() -> None:
    # Milestone value 120 t x 13200 = 1,584,000; shortfall 30 t is
    # worth 396,000 and 500 bp of that is exactly 19,800.
    short = service_credit_cents(
        target_kg=120000,
        achieved_kg=90000,
        price_cents_per_tonne=13200,
        credit_rate_bp=500,
        days_late=0,
        late_rate_bp_per_day=25,
    )
    assert short.milestone_value_cents == 1584000
    assert short.shortfall_kg == 30000
    assert short.shortfall_cents == 19800
    assert short.late_cents == 0
    assert short.amount_cents == 19800
    assert short.kind == "shortfall"
    # Ten late days at 25 bp/day = 250 bp of 1,584,000 = 39,600.
    late = service_credit_cents(
        target_kg=120000,
        achieved_kg=120000,
        price_cents_per_tonne=13200,
        credit_rate_bp=500,
        days_late=10,
        late_rate_bp_per_day=25,
    )
    assert late.amount_cents == 39600
    assert late.kind == "late"
    both = service_credit_cents(
        target_kg=120000,
        achieved_kg=90000,
        price_cents_per_tonne=13200,
        credit_rate_bp=500,
        days_late=10,
        late_rate_bp_per_day=25,
    )
    assert both.amount_cents == 59400
    assert both.kind == "shortfall_and_late"
    met = service_credit_cents(
        target_kg=120000,
        achieved_kg=125000,
        price_cents_per_tonne=13200,
        credit_rate_bp=500,
        days_late=0,
        late_rate_bp_per_day=25,
    )
    assert met.amount_cents == 0
    assert met.kind == "other"
    # Total is capped at the milestone value, never above it.
    capped = service_credit_cents(
        target_kg=120000,
        achieved_kg=0,
        price_cents_per_tonne=13200,
        credit_rate_bp=10000,
        days_late=100,
        late_rate_bp_per_day=200,
    )
    assert capped.amount_cents == 1584000
    with pytest.raises(ValidationError):
        service_credit_cents(
            target_kg=-1,
            achieved_kg=0,
            price_cents_per_tonne=13200,
            credit_rate_bp=500,
            days_late=0,
            late_rate_bp_per_day=25,
        )


def test_fulfilment_bp_exact() -> None:
    assert fulfilment_bp(90000, 120000) == 7500
    assert fulfilment_bp(120000, 120000) == 10000
    assert fulfilment_bp(130000, 120000) == 10833
    assert fulfilment_bp(100, 0) == 0
    with pytest.raises(ValidationError):
        fulfilment_bp(-1, 120000)


def seed_bid(
    store: Store,
    registry: SpecRegistry,
    tender_id: int,
    party_id: int,
    code: str,
    price: int,
    quality: int,
    service: int,
    offered_kg: int = 480000,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "tender-bid",
        {
            "code": code,
            "tender_id": tender_id,
            "party_id": party_id,
            "price_cents_per_tonne": price,
            "offered_kg": offered_kg,
            "quality_score_bp": quality,
            "service_score_bp": service,
            "submitted_on": "2026-11-15",
        },
    )


def seed_evaluating_tender(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "TEN1"
) -> tuple[int, int, int]:
    """Tender in evaluating with the cheap and the quality bid."""
    tender = seed_tender(store, registry, ids, code=code)
    tender_id = int(str(tender["id"]))
    cheap = seed_bid(store, registry, tender_id, ids["buyer_id"], f"{code}-B1", 12000, 8000, 7000)
    quality = seed_bid(
        store, registry, tender_id, ids["rival_id"], f"{code}-B2", 13500, 9000, 8500, 500000
    )
    transition_record(store, registry, "tender", tender_id, "open")
    transition_record(store, registry, "tender", tender_id, "evaluating")
    return tender_id, int(str(cheap["id"])), int(str(quality["id"]))


def test_score_tender_bids_exact_ranking(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tender_id, cheap_id, quality_id = seed_evaluating_tender(store, registry, ids)
    ranked = score_tender_bids(store, registry, tender_id)
    assert [row["code"] for row in ranked] == ["TEN1-B1", "TEN1-B2"]
    assert ranked[0]["price_score_bp"] == 10000
    assert ranked[0]["total_score_bp"] == 9050
    assert ranked[1]["price_score_bp"] == 8889
    assert ranked[1]["total_score_bp"] == 8858
    stored = get_record(store, registry, "tender-bid", quality_id)
    assert stored["total_score_bp"] == 8858
    assert get_record(store, registry, "tender-bid", cheap_id)["status"] == "submitted"


def test_score_tender_bids_refuses_bad_state(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tender = seed_tender(store, registry, ids)
    tender_id = int(str(tender["id"]))
    with pytest.raises(ConflictError, match="not scoreable"):
        score_tender_bids(store, registry, tender_id)
    transition_record(store, registry, "tender", tender_id, "open")
    with pytest.raises(ConflictError, match="no live bids"):
        score_tender_bids(store, registry, tender_id)


def test_award_tender_creates_contract_and_line(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tender_id, cheap_id, quality_id = seed_evaluating_tender(store, registry, ids)
    result = award_tender(
        store,
        registry,
        tender_id,
        contract_code="CON1",
        line_code="LINE1",
        starts_on="2027-01-01",
        ends_on="2027-12-31",
        min_kg_per_month=40000,
    )
    contract = result["contract"]
    assert isinstance(contract, dict)
    assert contract["status"] == "draft"
    assert contract["party_id"] == ids["buyer_id"]
    assert contract["price_cents_per_tonne"] == 12000
    assert contract["min_kg_per_month"] == 40000
    line = result["line"]
    assert isinstance(line, dict)
    assert line["committed_kg"] == 480000
    assert line["delivered_kg"] == 0
    assert line["status"] == "pending"
    assert line["facility_id"] == ids["facility_id"]
    tender = get_record(store, registry, "tender", tender_id)
    assert tender["status"] == "awarded"
    assert tender["awarded_contract_id"] == contract["id"]
    assert get_record(store, registry, "tender-bid", cheap_id)["status"] == "won"
    assert get_record(store, registry, "tender-bid", quality_id)["status"] == "lost"


def test_award_tender_rolls_back_on_duplicate_code(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    seed_contract(store, registry, ids, code="CON1")
    tender_id, cheap_id, quality_id = seed_evaluating_tender(store, registry, ids)
    with pytest.raises(ConflictError):
        award_tender(
            store,
            registry,
            tender_id,
            contract_code="CON1",
            line_code="LINE1",
            starts_on="2027-01-01",
            ends_on="2027-12-31",
        )
    # Nothing moved: tender still evaluating, bids still live, no line.
    tender = get_record(store, registry, "tender", tender_id)
    assert tender["status"] == "evaluating"
    assert tender["awarded_contract_id"] is None
    assert get_record(store, registry, "tender-bid", cheap_id)["status"] == "submitted"
    assert get_record(store, registry, "tender-bid", quality_id)["status"] == "submitted"
    assert store.scalar("SELECT COUNT(*) FROM contract_lines") == 0


def test_award_tender_refuses_open_tender_and_bad_term(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    tender = seed_tender(store, registry, ids)
    tender_id = int(str(tender["id"]))
    transition_record(store, registry, "tender", tender_id, "open")
    with pytest.raises(ConflictError, match="not evaluating"):
        award_tender(
            store,
            registry,
            tender_id,
            contract_code="CON1",
            line_code="LINE1",
            starts_on="2027-01-01",
            ends_on="2027-12-31",
        )
    tender_id, _, _ = seed_evaluating_tender(store, registry, ids, code="TEN2")
    with pytest.raises(ValidationError, match="ends_on"):
        award_tender(
            store,
            registry,
            tender_id,
            contract_code="CON2",
            line_code="LINE2",
            starts_on="2027-12-31",
            ends_on="2027-01-01",
        )


def seed_signed_amendment(
    store: Store,
    registry: SpecRegistry,
    contract_id: int,
    *,
    signed_on: str = "2026-12-20",
    insurance_expires_on: str = "2027-12-31",
    code: str = "AMD1",
) -> dict[str, object]:
    amendment = create_record(
        store,
        registry,
        "contract-amendment",
        {
            "code": code,
            "contract_id": contract_id,
            "kind": "insurance_renewal",
            "summary": "Cover and signature on file",
            "effective_on": "2027-01-01",
        },
    )
    return sign_amendment(
        store,
        registry,
        int(str(amendment["id"])),
        signed_on=signed_on,
        insurance_expires_on=insurance_expires_on,
    )


def test_activation_blockers_cover_each_gate(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract = seed_contract(store, registry, ids)
    contract_id = int(str(contract["id"]))
    blockers = activation_blockers(store, registry, contract_id, on_date="2027-01-01")
    assert blockers == (
        "contract CON1 has no signed amendment",
        "contract CON1 has no committed line",
    )
    seed_line(store, registry, ids, contract_id)
    seed_signed_amendment(store, registry, contract_id, insurance_expires_on="2026-12-31")
    assert activation_blockers(store, registry, contract_id, on_date="2027-01-01") == (
        "contract CON1 insurance expired 2026-12-31",
    )
    seed_signed_amendment(
        store, registry, contract_id, code="AMD2", insurance_expires_on="2027-06-30"
    )
    assert activation_blockers(store, registry, contract_id, on_date="2027-01-01") == ()
    assert activation_blockers(store, registry, contract_id, on_date="2028-01-01") == (
        "contract CON1 ended 2027-12-31",
        "contract CON1 insurance expired 2027-06-30",
    )


def test_activate_contract_moves_lines_atomically(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract = seed_contract(store, registry, ids)
    contract_id = int(str(contract["id"]))
    line = seed_line(store, registry, ids, contract_id)
    with pytest.raises(ConflictError, match="no signed amendment"):
        activate_contract(store, registry, contract_id, on_date="2027-01-01")
    assert get_record(store, registry, "contract", contract_id)["status"] == "draft"
    seed_signed_amendment(store, registry, contract_id)
    active = activate_contract(store, registry, contract_id, on_date="2027-01-01")
    assert active["status"] == "active"
    assert get_record(store, registry, "contract-line", int(str(line["id"])))["status"] == "active"
    with pytest.raises(ConflictError, match="not draft"):
        activate_contract(store, registry, contract_id, on_date="2027-01-02")


def seed_active_contract(
    store: Store, registry: SpecRegistry, ids: dict[str, int]
) -> tuple[int, int]:
    """Active contract CON1 with active line LINE1; returns both ids."""
    contract = seed_contract(store, registry, ids)
    contract_id = int(str(contract["id"]))
    line = seed_line(store, registry, ids, contract_id)
    seed_signed_amendment(store, registry, contract_id)
    activate_contract(store, registry, contract_id, on_date="2027-01-01")
    return contract_id, int(str(line["id"]))


def make_amendment(store: Store, registry: SpecRegistry, values: dict[str, object]) -> int:
    amendment = create_record(store, registry, "contract-amendment", values)
    amendment_id = int(str(amendment["id"]))
    sign_amendment(store, registry, amendment_id, signed_on="2027-02-01")
    return amendment_id


def test_apply_extension_and_price_amendments(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract_id, _ = seed_active_contract(store, registry, ids)
    extension = make_amendment(
        store,
        registry,
        {
            "code": "AMD-EXT",
            "contract_id": contract_id,
            "kind": "extension",
            "summary": "Extend to mid-2028",
            "effective_on": "2027-12-01",
            "new_ends_on": "2028-06-30",
        },
    )
    applied = apply_amendment(store, registry, extension)
    assert applied["status"] == "applied"
    assert get_record(store, registry, "contract", contract_id)["ends_on"] == "2028-06-30"
    backwards = make_amendment(
        store,
        registry,
        {
            "code": "AMD-BACK",
            "contract_id": contract_id,
            "kind": "extension",
            "summary": "Shorten the term",
            "effective_on": "2027-12-01",
            "new_ends_on": "2028-01-31",
        },
    )
    with pytest.raises(ValidationError, match="forward"):
        apply_amendment(store, registry, backwards)
    assert get_record(store, registry, "contract-amendment", backwards)["status"] == "signed"
    price = make_amendment(
        store,
        registry,
        {
            "code": "AMD-PRICE",
            "contract_id": contract_id,
            "kind": "price_change",
            "summary": "Renegotiated price",
            "effective_on": "2027-03-01",
            "new_price_cents_per_tonne": 14000,
        },
    )
    apply_amendment(store, registry, price)
    contract = get_record(store, registry, "contract", contract_id)
    assert contract["price_cents_per_tonne"] == 14000


def test_apply_volume_amendment_and_refusals(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract_id, line_id = seed_active_contract(store, registry, ids)
    volume = make_amendment(
        store,
        registry,
        {
            "code": "AMD-VOL",
            "contract_id": contract_id,
            "line_id": line_id,
            "kind": "volume_change",
            "summary": "Extra 20 tonnes",
            "effective_on": "2027-03-01",
            "delta_kg": 20000,
        },
    )
    apply_amendment(store, registry, volume)
    assert get_record(store, registry, "contract-line", line_id)["committed_kg"] == 500000
    too_much = make_amendment(
        store,
        registry,
        {
            "code": "AMD-CUT",
            "contract_id": contract_id,
            "line_id": line_id,
            "kind": "volume_change",
            "summary": "Cancel everything and more",
            "effective_on": "2027-03-01",
            "delta_kg": -500001,
        },
    )
    with pytest.raises(ValidationError, match="negative"):
        apply_amendment(store, registry, too_much)
    assert get_record(store, registry, "contract-line", line_id)["committed_kg"] == 500000
    draft = create_record(
        store,
        registry,
        "contract-amendment",
        {
            "code": "AMD-DRAFT",
            "contract_id": contract_id,
            "kind": "other",
            "summary": "Unsigned note",
            "effective_on": "2027-03-01",
        },
    )
    with pytest.raises(ConflictError, match="not signed"):
        apply_amendment(store, registry, int(str(draft["id"])))


def test_record_delivery_fulfils_line(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    _, line_id = seed_active_contract(store, registry, ids)
    updated = record_delivery(store, registry, line_id, kg=120000, on_date="2027-03-31")
    assert updated["delivered_kg"] == 120000
    assert updated["status"] == "active"
    with pytest.raises(ConflictError, match="outside"):
        record_delivery(store, registry, line_id, kg=1000, on_date="2028-01-15")
    with pytest.raises(ValidationError):
        record_delivery(store, registry, line_id, kg=0, on_date="2027-04-01")
    fulfilled = record_delivery(store, registry, line_id, kg=360000, on_date="2027-12-15")
    assert fulfilled["delivered_kg"] == 480000
    assert fulfilled["status"] == "fulfilled"
    with pytest.raises(ConflictError, match="not active"):
        record_delivery(store, registry, line_id, kg=1000, on_date="2027-12-20")


def seed_milestone(
    store: Store, registry: SpecRegistry, contract_id: int, line_id: int, code: str = "MS1"
) -> int:
    milestone = create_record(
        store,
        registry,
        "contract-milestone",
        {
            "code": code,
            "contract_id": contract_id,
            "line_id": line_id,
            "title": "Q1 volume",
            "due_on": "2027-03-31",
            "target_kg": 120000,
            "credit_rate_bp": 500,
            "late_rate_bp_per_day": 25,
        },
    )
    return int(str(milestone["id"]))


def test_complete_milestone_met_on_time(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract_id, line_id = seed_active_contract(store, registry, ids)
    milestone_id = seed_milestone(store, registry, contract_id, line_id)
    result = complete_milestone(
        store, registry, milestone_id, achieved_kg=120000, completed_on="2027-03-31"
    )
    milestone = result["milestone"]
    assert isinstance(milestone, dict)
    assert milestone["status"] == "met"
    assert milestone["achieved_kg"] == 120000
    assert result["credit"] is None
    assert result["days_late"] == 0
    assert get_record(store, registry, "contract-line", line_id)["delivered_kg"] == 120000
    with pytest.raises(ConflictError, match="not pending"):
        complete_milestone(
            store, registry, milestone_id, achieved_kg=120000, completed_on="2027-04-01"
        )


def test_complete_milestone_missed_earns_exact_credit(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract_id, line_id = seed_active_contract(store, registry, ids)
    milestone_id = seed_milestone(store, registry, contract_id, line_id)
    # 30 t short at 13200 = 396,000 basis share 500 bp = 19,800;
    # 10 days late at 25 bp/day on 1,584,000 = 39,600; total 59,400.
    result = complete_milestone(
        store,
        registry,
        milestone_id,
        achieved_kg=90000,
        completed_on="2027-04-10",
        credit_code="CR1",
    )
    milestone = result["milestone"]
    assert isinstance(milestone, dict)
    assert milestone["status"] == "missed"
    assert result["days_late"] == 10
    credit = result["credit"]
    assert isinstance(credit, dict)
    assert credit["status"] == "accrued"
    assert credit["kind"] == "shortfall_and_late"
    assert credit["basis_cents"] == 1584000
    assert credit["rate_bp"] == 500
    assert credit["amount_cents"] == 59400
    assert credit["milestone_id"] == milestone_id
    assert get_record(store, registry, "contract-line", line_id)["delivered_kg"] == 90000


def test_complete_milestone_rolls_back_on_duplicate_credit(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    contract_id, line_id = seed_active_contract(store, registry, ids)
    first = seed_milestone(store, registry, contract_id, line_id, code="MS1")
    complete_milestone(
        store,
        registry,
        first,
        achieved_kg=90000,
        completed_on="2027-03-31",
        credit_code="CR1",
    )
    second = seed_milestone(store, registry, contract_id, line_id, code="MS2")
    with pytest.raises(ConflictError):
        complete_milestone(
            store,
            registry,
            second,
            achieved_kg=90000,
            completed_on="2027-03-31",
            credit_code="CR1",
        )
    milestone = get_record(store, registry, "contract-milestone", second)
    assert milestone["status"] == "pending"
    assert milestone["achieved_kg"] == 0
    assert get_record(store, registry, "contract-line", line_id)["delivered_kg"] == 90000
    with pytest.raises(ValidationError, match="credit_code"):
        complete_milestone(store, registry, second, achieved_kg=90000, completed_on="2027-03-31")


def test_apply_price_review_moves_contract_and_lines(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract_id, line_id = seed_active_contract(store, registry, ids)
    index = create_record(
        store,
        registry,
        "price-index",
        {
            "code": "IDX1",
            "material_id": ids["material_id"],
            "index_name": "PET bale index",
            "period_start": "2027-03-01",
            "period_end": "2027-03-31",
            "index_cents_per_tonne": 13800,
            "movement_bp": 420,
        },
    )
    index_id = int(str(index["id"]))
    with pytest.raises(ConflictError, match="not published"):
        apply_price_review(
            store,
            registry,
            code="REV1",
            contract_id=contract_id,
            reviewed_on="2027-04-01",
            effective_on="2027-04-01",
            index_movement_bp=420,
            cap_bp=300,
            floor_bp=200,
            price_index_id=index_id,
        )
    transition_record(store, registry, "price-index", index_id, "published")
    review = apply_price_review(
        store,
        registry,
        code="REV1",
        contract_id=contract_id,
        reviewed_on="2027-04-01",
        effective_on="2027-04-01",
        index_movement_bp=420,
        cap_bp=300,
        floor_bp=200,
        price_index_id=index_id,
    )
    assert review["status"] == "applied"
    assert review["old_price_cents_per_tonne"] == 13200
    assert review["applied_movement_bp"] == 300
    assert review["new_price_cents_per_tonne"] == 13596
    assert get_record(store, registry, "contract", contract_id)["price_cents_per_tonne"] == 13596
    assert get_record(store, registry, "contract-line", line_id)["price_cents_per_tonne"] == 13596
    # A fall beyond the floor: 13596 * 0.98 = 13324.08 -> 13324.
    fall = apply_price_review(
        store,
        registry,
        code="REV2",
        contract_id=contract_id,
        reviewed_on="2027-07-01",
        effective_on="2027-07-01",
        index_movement_bp=-450,
        cap_bp=300,
        floor_bp=200,
    )
    assert fall["applied_movement_bp"] == -200
    assert fall["new_price_cents_per_tonne"] == 13324


def test_sweep_contracts_expires_and_lists_renewals(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract_id, _ = seed_active_contract(store, registry, ids)
    result = sweep_contracts(store, registry, on_date="2027-12-15", renew_within_days=30)
    assert result["expired"] == []
    candidates = result["renewal_candidates"]
    assert isinstance(candidates, list)
    assert [row["code"] for row in candidates] == ["CON1"]
    assert get_record(store, registry, "contract", contract_id)["status"] == "active"
    swept = sweep_contracts(store, registry, on_date="2028-01-01")
    expired = swept["expired"]
    assert isinstance(expired, list)
    assert [row["code"] for row in expired] == ["CON1"]
    assert get_record(store, registry, "contract", contract_id)["status"] == "expired"
    again = sweep_contracts(store, registry, on_date="2028-01-02")
    assert again["expired"] == []
    with pytest.raises(ValidationError):
        sweep_contracts(store, registry, on_date="2028-01-02", renew_within_days=-1)


def test_committed_vs_delivered_report(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract_id, line_id = seed_active_contract(store, registry, ids)
    record_delivery(store, registry, line_id, kg=120000, on_date="2027-03-31")
    rows = committed_vs_delivered(store)
    assert len(rows) == 1
    row = rows[0]
    assert row["contract_code"] == "CON1"
    assert row["lines"] == 1
    assert row["committed_kg"] == 480000
    assert row["delivered_kg"] == 120000
    assert row["shortfall_kg"] == 360000
    assert row["fulfilment_bp"] == 2500
    lines = line_fulfilment(store, contract_id)
    assert lines[0]["code"] == "LINE1"
    assert lines[0]["fulfilment_bp"] == 2500
    # 480 t committed at 13200 cents/t = 6,336,000 cents exactly.
    assert lines[0]["committed_value_cents"] == 6336000
    totals = contract_status_totals(store)
    assert totals == [
        {
            "status": "active",
            "contracts": 1,
            "committed_kg": 480000,
            "delivered_kg": 120000,
        }
    ]
    exposure = party_contract_exposure(store)
    assert exposure == [
        {
            "party_id": ids["buyer_id"],
            "lines": 1,
            "committed_kg": 480000,
            "delivered_kg": 120000,
            "committed_value_cents": 6336000,
        }
    ]


def test_tender_and_milestone_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tender_id, _, _ = seed_evaluating_tender(store, registry, ids)
    score_tender_bids(store, registry, tender_id)
    pipeline = tender_pipeline(store)
    assert pipeline == [
        {
            "status": "evaluating",
            "tenders": 1,
            "estimated_kg": 480000,
            "live_bids": 2,
            "bids": 2,
        }
    ]
    rankings = bid_rankings(store, tender_id)
    assert [row["total_score_bp"] for row in rankings] == [9050, 8858]
    contract_id, line_id = seed_active_contract(store, registry, ids)
    milestone_id = seed_milestone(store, registry, contract_id, line_id)
    overdue = overdue_milestones(store, on_date="2027-04-10")
    assert len(overdue) == 1
    assert overdue[0]["days_overdue"] == 10
    complete_milestone(
        store,
        registry,
        milestone_id,
        achieved_kg=90000,
        completed_on="2027-04-10",
        credit_code="CR1",
    )
    assert overdue_milestones(store, on_date="2027-04-10") == []
    assert milestone_outcomes(store) == [
        {"status": "missed", "milestones": 1, "target_kg": 120000, "achieved_kg": 90000}
    ]
    assert service_credit_totals(store) == [
        {
            "status": "accrued",
            "kind": "shortfall_and_late",
            "credits": 1,
            "basis_cents": 1584000,
            "amount_cents": 59400,
        }
    ]


def test_expiring_unsigned_and_review_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract_id, _ = seed_active_contract(store, registry, ids)
    expiring = expiring_contracts(store, on_date="2027-12-15", within_days=30)
    assert len(expiring) == 1
    assert expiring[0]["code"] == "CON1"
    assert expiring[0]["days_remaining"] == 16
    assert expiring_contracts(store, on_date="2027-11-01", within_days=30) == []
    create_record(
        store,
        registry,
        "contract-amendment",
        {
            "code": "AMD-WAIT",
            "contract_id": contract_id,
            "kind": "other",
            "summary": "Waiting on signature",
            "effective_on": "2027-05-01",
        },
    )
    unsigned = unsigned_amendments(store)
    assert [row["code"] for row in unsigned] == ["AMD-WAIT"]
    apply_price_review(
        store,
        registry,
        code="REV1",
        contract_id=contract_id,
        reviewed_on="2027-04-01",
        effective_on="2027-04-01",
        index_movement_bp=420,
        cap_bp=300,
        floor_bp=200,
    )
    history = price_review_history(store, contract_id)
    assert len(history) == 1
    assert history[0]["new_price_cents_per_tonne"] == 13596
    assert history[0]["status"] == "applied"


def run_cli(store: Store, registry: SpecRegistry, argv: list[str]) -> object:
    parser = argparse.ArgumentParser()
    parser.add_argument("--actor", default="cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_contract_commands(subparsers)
    args = parser.parse_args(argv)
    return args.handler(store, registry, args)


def test_cli_tender_award_and_activation_flow(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tender_id, _, _ = seed_evaluating_tender(store, registry, ids)
    scored = run_cli(store, registry, ["score-tender", "--tender-id", str(tender_id)])
    assert isinstance(scored, dict)
    ranked = scored["ranked_bids"]
    assert isinstance(ranked, list)
    assert ranked[0]["total_score_bp"] == 9050
    awarded = run_cli(
        store,
        registry,
        [
            "award-tender",
            "--tender-id",
            str(tender_id),
            "--contract-code",
            "CON1",
            "--line-code",
            "LINE1",
            "--starts-on",
            "2027-01-01",
            "--ends-on",
            "2027-12-31",
        ],
    )
    assert isinstance(awarded, dict)
    contract = awarded["contract"]
    assert isinstance(contract, dict)
    contract_id = int(str(contract["id"]))
    blockers = run_cli(
        store,
        registry,
        ["contract-blockers", "--contract-id", str(contract_id), "--on", "2027-01-01"],
    )
    assert blockers == {"blockers": ["contract CON1 has no signed amendment"]}
    amendment = create_record(
        store,
        registry,
        "contract-amendment",
        {
            "code": "AMD1",
            "contract_id": contract_id,
            "kind": "insurance_renewal",
            "summary": "Cover on file",
            "effective_on": "2027-01-01",
        },
    )
    run_cli(
        store,
        registry,
        [
            "sign-amendment",
            "--amendment-id",
            str(amendment["id"]),
            "--signed-on",
            "2026-12-20",
            "--insurance-expires-on",
            "2027-12-31",
        ],
    )
    active = run_cli(
        store,
        registry,
        ["activate-contract", "--contract-id", str(contract_id), "--on", "2027-01-01"],
    )
    assert isinstance(active, dict)
    assert active["status"] == "active"


def test_cli_report_and_sweep(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    seed_active_contract(store, registry, ids)
    report = run_cli(store, registry, ["contracts-report", "--on", "2027-06-01"])
    assert isinstance(report, dict)
    assert set(report) == {
        "committed_vs_delivered",
        "contract_status",
        "tender_pipeline",
        "milestone_outcomes",
        "overdue_milestones",
        "service_credits",
        "expiring_contracts",
        "party_exposure",
        "unsigned_amendments",
    }
    committed = report["committed_vs_delivered"]
    assert isinstance(committed, list)
    assert committed[0]["committed_kg"] == 480000
    swept = run_cli(store, registry, ["sweep-contracts", "--on", "2028-01-01"])
    assert isinstance(swept, dict)
    expired = swept["expired"]
    assert isinstance(expired, list)
    assert [row["code"] for row in expired] == ["CON1"]
