"""Diversion credit operations: issue, redeem, expire.

Split from :mod:`sortmark.residual_ops`, which re-exports these
names. Checks and writes share one transaction, so a credit
cannot be redeemed twice.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.residual_rules import credit_value_cents
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date

_check_facility = require_at_facility


def issue_diversion_credit(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    scheme: str,
    credited_on: str,
    diverted_kg: int,
    rate_cents_per_tonne: int,
    bonus_bp: int = 0,
    expires_on: str = "",
    stream_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue a diversion credit priced from its diverted weight.

    A named stream must belong to the facility and not be
    retired; an expiry before the credit date is refused. The
    value is computed once here and stored, so redemption never
    reprices history.
    """
    require_date("credited_on", credited_on)
    require_positive("diverted_kg", diverted_kg)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < credited_on:
            raise ValidationError("expires_on must not be before credited_on")
    value = credit_value_cents(diverted_kg, rate_cents_per_tonne, bonus_bp)
    with store.transaction():
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "scheme": scheme,
            "credited_on": credited_on,
            "diverted_kg": diverted_kg,
            "rate_cents_per_tonne": rate_cents_per_tonne,
            "value_cents": value,
            "expires_on": expires_on,
        }
        if stream_id is not None:
            stream = get_record(store, registry, "residual-stream", stream_id)
            _check_facility(stream, facility_id, "stream")
            if str(stream["status"]) == "retired":
                raise ConflictError(f"stream {stream['code']} is retired")
            values["stream_id"] = stream_id
        credit = create_record(store, registry, "diversion-credit", values, actor=actor)
    return {"credit": credit, "value_cents": value}


def redeem_diversion_credit(
    store: Store,
    registry: SpecRegistry,
    credit_id: int,
    *,
    redeemed_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Redeem an issued credit before its expiry date.

    Redemption is final: a redeemed credit cannot move again, and
    a credit past expiry must be expired, never quietly redeemed
    late. The stored value is reported unchanged.
    """
    require_date("redeemed_on", redeemed_on)
    with store.transaction():
        credit = get_record(store, registry, "diversion-credit", credit_id)
        if str(credit["status"]) != "issued":
            raise ConflictError(f"credit {credit['code']} is {credit['status']}")
        if redeemed_on < str(credit["credited_on"]):
            raise ValidationError("redeemed_on must not be before credited_on")
        expires_on = str(credit["expires_on"])
        if expires_on and redeemed_on > expires_on:
            raise ConflictError(f"credit {credit['code']} expired on {expires_on}")
        redeemed = transition_record(
            store, registry, "diversion-credit", credit_id, "redeemed", actor=actor
        )
    return {"credit": redeemed, "value_cents": row_int(credit, "value_cents")}


def expire_diversion_credit(
    store: Store,
    registry: SpecRegistry,
    credit_id: int,
    *,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Expire an issued credit whose expiry date has passed."""
    require_date("on_date", on_date)
    with store.transaction():
        credit = get_record(store, registry, "diversion-credit", credit_id)
        if str(credit["status"]) != "issued":
            raise ConflictError(f"credit {credit['code']} is {credit['status']}")
        expires_on = str(credit["expires_on"])
        if not expires_on:
            raise ConflictError(f"credit {credit['code']} has no expiry date")
        if on_date <= expires_on:
            raise ConflictError(f"credit {credit['code']} runs until {expires_on}")
        expired = transition_record(
            store, registry, "diversion-credit", credit_id, "expired", actor=actor
        )
    return {"credit": expired}
