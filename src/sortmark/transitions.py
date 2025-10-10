"""State transitions and partial updates on spec-driven records.

The implementations live in :mod:`sortmark.records` with the rest
of the record engine; this module re-exports them for callers
that have not moved to the engine import yet.
"""

from sortmark.records import transition_record, update_record

__all__ = ["transition_record", "update_record"]
