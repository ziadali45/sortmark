"""Spec-driven CLI construction.

Each entity spec becomes a command group with add/list/show/update/
transition subcommands whose flags come from the spec fields. Domain
commands (receive, grade, price, reports) are added explicitly in
``cli.py`` on top of these groups.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from typing import TypeAlias

from sortmark.records import count_records, create_record, get_record, list_records
from sortmark.specs import EntitySpec, SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record

Handler = Callable[[Store, SpecRegistry, argparse.Namespace], object]
SubParsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"


def emit(payload: object) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))


def _add_field_flags(parser: argparse.ArgumentParser, spec: EntitySpec) -> None:
    for field_spec in spec.fields:
        if field_spec.name == spec.status_field:
            continue  # records start at the default status; see transitions
        parser.add_argument(
            f"--{field_spec.name.replace('_', '-')}",
            dest=field_spec.name,
            type=field_spec.cli_type,
            default=None,
            required=field_spec.required and field_spec.default is None,
        )


def _values_from_args(spec: EntitySpec, args: argparse.Namespace) -> dict[str, object]:
    values: dict[str, object] = {}
    for field_spec in spec.fields:
        value = getattr(args, field_spec.name, None)
        if value is not None:
            values[field_spec.name] = value
    return values


def add_entity_group(subparsers: SubParsers, spec: EntitySpec) -> None:
    group = subparsers.add_parser(spec.name, help=f"{spec.name} records")
    actions = group.add_subparsers(dest="action", required=True)

    add = actions.add_parser("add", help=f"create a {spec.name}")
    _add_field_flags(add, spec)
    add.set_defaults(
        handler=lambda store, registry, args: create_record(
            store, registry, spec.name, _values_from_args(spec, args), actor=args.actor
        )
    )

    listing = actions.add_parser("list", help=f"list {spec.name} records")
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--offset", type=int, default=0)
    listing.set_defaults(
        handler=lambda store, registry, args: {
            "count": count_records(store, registry, spec.name),
            "records": list_records(
                store, registry, spec.name, limit=args.limit, offset=args.offset
            ),
        }
    )

    show = actions.add_parser("show", help=f"show one {spec.name}")
    show.add_argument("id", type=int)
    show.set_defaults(
        handler=lambda store, registry, args: get_record(store, registry, spec.name, args.id)
    )

    update = actions.add_parser("update", help=f"update a {spec.name}")
    update.add_argument("id", type=int)
    for field_spec in spec.fields:
        if field_spec.name == spec.status_field:
            continue  # status moves via the transition subcommand only
        update.add_argument(
            f"--{field_spec.name.replace('_', '-')}",
            dest=field_spec.name,
            type=field_spec.cli_type,
            default=None,
        )
    update.set_defaults(
        handler=lambda store, registry, args: update_record(
            store, registry, spec.name, args.id, _values_from_args(spec, args), actor=args.actor
        )
    )

    if spec.status_field is not None:
        move = actions.add_parser("transition", help=f"move {spec.name} status")
        move.add_argument("id", type=int)
        move.add_argument("target")
        move.set_defaults(
            handler=lambda store, registry, args: transition_record(
                store, registry, spec.name, args.id, args.target, actor=args.actor
            )
        )
