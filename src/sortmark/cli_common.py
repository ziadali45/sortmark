"""Spec-driven CLI construction.

Each entity spec becomes a command group with add/list/show/update/
transition subcommands whose flags come from the spec fields. Domain
commands (receive, grade, price, reports) are added explicitly in
``cli.py`` on top of these groups, declared through
:func:`add_domain_command` so a command is data — name, flags and
the operation it calls — rather than repeated parser boilerplate.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeAlias

from sortmark.records import (
    count_records,
    create_record,
    get_record,
    list_records,
    transition_record,
    update_record,
)
from sortmark.specs import EntitySpec, SpecRegistry
from sortmark.store import Record, Store

Handler = Callable[[Store, SpecRegistry, argparse.Namespace], object]
SubParsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"


def emit(payload: object) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))


@dataclass(frozen=True)
class CommandArg:
    """One flag on a domain command, declared as data."""

    flag: str
    kind: type = str
    required: bool = False
    default: object = None
    store_true: bool = False
    help_text: str = ""
    choices: tuple[str, ...] | None = None
    append: bool = False
    dest: str | None = None


def code_arg() -> CommandArg:
    """The required ``--code`` flag every create command carries."""
    return CommandArg("--code", required=True)


def facility_arg() -> CommandArg:
    """The required ``--facility-id`` flag scoping a command to a plant."""
    return CommandArg("--facility-id", kind=int, required=True)


def on_arg() -> CommandArg:
    """The required ``--on`` report date flag."""
    return CommandArg("--on", required=True, help_text="ISO date")


def operator_arg() -> CommandArg:
    """The required ``--operator`` flag naming who ran an operation."""
    return CommandArg("--operator", required=True)


def label_arg() -> CommandArg:
    """The required ``--label`` flag naming a configured entity."""
    return CommandArg("--label", required=True)


def party_arg() -> CommandArg:
    """The optional ``--party-id`` counterparty filter flag."""
    return CommandArg("--party-id", kind=int)


def add_domain_command(
    subparsers: SubParsers,
    name: str,
    help_text: str,
    args: tuple[CommandArg, ...],
    handler: Handler,
) -> None:
    """Register one domain command from its declaration."""
    parser = subparsers.add_parser(name, help=help_text)
    for arg in args:
        if arg.store_true:
            parser.add_argument(
                arg.flag, action="store_true", dest=arg.dest, help=arg.help_text or None
            )
        elif arg.append:
            parser.add_argument(
                arg.flag,
                action="append",
                dest=arg.dest,
                required=arg.required,
                default=arg.default,
                help=arg.help_text or None,
            )
        else:
            parser.add_argument(
                arg.flag,
                type=arg.kind,
                dest=arg.dest,
                required=arg.required,
                default=arg.default,
                choices=arg.choices,
                help=arg.help_text or None,
            )
    parser.set_defaults(handler=handler)


def call_handler(operation: Callable[..., object], *names: str) -> Handler:
    """Handler calling ``operation(store, registry, **flags, actor=...)``.

    Flag destinations are the operation's keyword names, so the
    declaration lists each name once instead of spelling a lambda
    that forwards every argument by hand.
    """

    def handler(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> object:
        values = {name: getattr(args, name) for name in names}
        return operation(store, registry, **values, actor=args.actor)

    return handler


def values_handler(operation: Callable[..., object], *names: str) -> Handler:
    """Handler calling ``operation(store, registry, values, actor=...)``.

    For operations that take one values mapping, the declaration
    lists each flag name once instead of spelling a lambda that
    rebuilds the mapping key by key.
    """

    def handler(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> object:
        values = {name: getattr(args, name) for name in names}
        return operation(store, registry, values, actor=args.actor)

    return handler


def id_handler(operation: Callable[..., object], id_name: str, *names: str) -> Handler:
    """Handler for an operation on one record named by a flag."""

    def handler(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> object:
        values = {name: getattr(args, name) for name in names}
        return operation(store, registry, getattr(args, id_name), **values, actor=args.actor)

    return handler


def report_handler(operation: Callable[..., object], *names: str) -> Handler:
    """Handler calling a read-only ``operation(store, registry, **flags)``.

    Reports take no actor, so unlike :func:`call_handler` nothing
    is injected; the declaration lists each flag name once instead
    of a forwarding function per report. A name may rename the
    flag destination as ``"on_date=on"`` when the report parameter
    and the flag differ.
    """

    def handler(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> object:
        values = {}
        for name in names:
            parameter, _, destination = name.partition("=")
            values[parameter] = getattr(args, destination or parameter)
        return operation(store, registry, **values)

    return handler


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


def _values_from_args(spec: EntitySpec, args: argparse.Namespace) -> Record:
    values: Record = {}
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
