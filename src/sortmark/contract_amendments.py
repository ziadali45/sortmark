"""Contract amendment signing and application.

Split from :mod:`sortmark.contracts`, which re-exports these
names. Application runs in one transaction and moves records
only through their declared status transitions.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def sign_amendment(
    store: Store,
    registry: SpecRegistry,
    amendment_id: int,
    *,
    signed_on: str,
    insurance_expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Sign a draft amendment, recording signature and insurance dates."""
    require_date("signed_on", signed_on)
    if insurance_expires_on:
        require_date("insurance_expires_on", insurance_expires_on)
    amendment = get_record(store, registry, "contract-amendment", amendment_id)
    if str(amendment["status"]) != "draft":
        raise ConflictError(f"amendment {amendment['code']} is {amendment['status']}, not draft")
    values: dict[str, object] = {"signed_on": signed_on}
    if insurance_expires_on:
        values["insurance_expires_on"] = insurance_expires_on
    with store.transaction():
        update_record(store, registry, "contract-amendment", amendment_id, values, actor=actor)
        return transition_record(
            store, registry, "contract-amendment", amendment_id, "signed", actor=actor
        )


def apply_amendment(
    store: Store, registry: SpecRegistry, amendment_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Apply a signed amendment to its contract (or line) atomically.

    Extensions move ``ends_on`` forward only; price changes need a
    positive price; volume changes never drive a commitment
    negative; insurance renewals must declare the new cover date.
    """
    amendment = get_record(store, registry, "contract-amendment", amendment_id)
    if str(amendment["status"]) != "signed":
        raise ConflictError(f"amendment {amendment['code']} is {amendment['status']}, not signed")
    contract = get_record(store, registry, "contract", row_int(amendment, "contract_id"))
    kind = str(amendment["kind"])
    with store.transaction():
        if kind == "extension":
            new_ends = str(amendment["new_ends_on"])
            if not new_ends or new_ends <= str(contract["ends_on"]):
                raise ValidationError("extension must move ends_on forward")
            update_record(
                store,
                registry,
                "contract",
                row_int(contract, "id"),
                {"ends_on": new_ends},
                actor=actor,
            )
        elif kind == "price_change":
            new_price = row_int(amendment, "new_price_cents_per_tonne")
            if new_price <= 0:
                raise ValidationError("price_change needs a positive new price")
            update_record(
                store,
                registry,
                "contract",
                row_int(contract, "id"),
                {"price_cents_per_tonne": new_price},
                actor=actor,
            )
        elif kind == "volume_change":
            if amendment["line_id"] is None:
                raise ValidationError("volume_change needs a contract line")
            line = get_record(store, registry, "contract-line", row_int(amendment, "line_id"))
            committed = row_int(line, "committed_kg") + row_int(amendment, "delta_kg")
            if committed < 0:
                raise ValidationError("volume_change would make committed_kg negative")
            update_record(
                store,
                registry,
                "contract-line",
                row_int(line, "id"),
                {"committed_kg": committed},
                actor=actor,
            )
        elif kind == "insurance_renewal" and not str(amendment["insurance_expires_on"]):
            raise ValidationError("insurance_renewal needs insurance_expires_on")
        return transition_record(
            store, registry, "contract-amendment", amendment_id, "applied", actor=actor
        )
