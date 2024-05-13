"""Domain command declarations build parsers and handlers exactly."""

import argparse

from sortmark.app import build_registry, open_store
from sortmark.cli_common import (
    CommandArg,
    add_domain_command,
    call_handler,
    id_handler,
    values_handler,
)


def build_demo_parser(calls: list[dict[str, object]]) -> argparse.ArgumentParser:
    def record(store: object, registry: object, **values: object) -> dict[str, object]:
        calls.append(values)
        return {"recorded": values["code"], "quantity": values["quantity"]}

    def close(store: object, registry: object, item_id: int, **values: object) -> object:
        calls.append({"item_id": item_id, **values})
        return {"closed": item_id, "force": values["force"]}

    parser = argparse.ArgumentParser(prog="demo")
    parser.add_argument("--actor", default="cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_domain_command(
        subparsers,
        "record-item",
        "record one item",
        (
            CommandArg("--code", required=True),
            CommandArg("--quantity", kind=int, required=True),
            CommandArg("--note", default=""),
        ),
        call_handler(record, "code", "quantity", "note"),
    )
    add_domain_command(
        subparsers,
        "close-item",
        "close one item",
        (
            CommandArg("--item-id", kind=int, required=True),
            CommandArg("--force", store_true=True),
        ),
        id_handler(close, "item_id", "force"),
    )
    return parser


def test_call_handler_forwards_flags_and_actor() -> None:
    calls: list[dict[str, object]] = []
    parser = build_demo_parser(calls)
    args = parser.parse_args(["--actor", "sam", "record-item", "--code", "A1", "--quantity", "7"])
    store = open_store(":memory:")
    try:
        result = args.handler(store, build_registry(), args)
    finally:
        store.close()
    assert result == {"recorded": "A1", "quantity": 7}
    assert calls == [{"code": "A1", "quantity": 7, "note": "", "actor": "sam"}]


def test_id_handler_forwards_id_flag_and_switch() -> None:
    calls: list[dict[str, object]] = []
    parser = build_demo_parser(calls)
    args = parser.parse_args(["close-item", "--item-id", "42", "--force"])
    store = open_store(":memory:")
    try:
        result = args.handler(store, build_registry(), args)
    finally:
        store.close()
    assert result == {"closed": 42, "force": True}
    assert calls == [{"item_id": 42, "force": True, "actor": "cli"}]


def test_values_handler_forwards_mapping_and_actor() -> None:
    calls: list[dict[str, object]] = []

    def register(
        store: object, registry: object, values: dict[str, object], actor: str = "cli"
    ) -> dict[str, object]:
        calls.append({**values, "actor": actor})
        return {"code": values["code"], "weight": values["weight"]}

    parser = argparse.ArgumentParser(prog="demo")
    parser.add_argument("--actor", default="cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_domain_command(
        subparsers,
        "register-item",
        "register one item",
        (
            CommandArg("--code", required=True),
            CommandArg("--weight", kind=int, default=0),
        ),
        values_handler(register, "code", "weight"),
    )
    args = parser.parse_args(["--actor", "sam", "register-item", "--code", "B2"])
    store = open_store(":memory:")
    try:
        result = args.handler(store, build_registry(), args)
    finally:
        store.close()
    assert result == {"code": "B2", "weight": 0}
    assert calls == [{"code": "B2", "weight": 0, "actor": "sam"}]


def test_command_arg_choices_and_append() -> None:
    parser = argparse.ArgumentParser(prog="demo")
    parser.add_argument("--actor", default="cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_domain_command(
        subparsers,
        "tag-item",
        "tag one item",
        (
            CommandArg("--kind", default="actual", choices=("actual", "estimated")),
            CommandArg("--share", append=True, required=True),
        ),
        call_handler(lambda store, registry, **values: values, "kind", "share"),
    )
    args = parser.parse_args(
        ["tag-item", "--kind", "estimated", "--share", "A:1", "--share", "B:2"]
    )
    assert args.kind == "estimated"
    assert args.share == ["A:1", "B:2"]


def test_command_arg_dest_renames_flag_for_operation() -> None:
    calls: list[dict[str, object]] = []

    def expire(store: object, registry: object, **values: object) -> dict[str, object]:
        calls.append(values)
        return {"on_date": values["on_date"]}

    parser = argparse.ArgumentParser(prog="demo")
    parser.add_argument("--actor", default="cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_domain_command(
        subparsers,
        "expire-items",
        "expire items past validity",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        call_handler(expire, "on_date"),
    )
    args = parser.parse_args(["--actor", "sam", "expire-items", "--on", "2027-01-31"])
    store = open_store(":memory:")
    try:
        result = args.handler(store, build_registry(), args)
    finally:
        store.close()
    assert result == {"on_date": "2027-01-31"}
    assert calls == [{"on_date": "2027-01-31", "actor": "sam"}]
    assert hasattr(args, "on") is False


def test_domain_command_help_names_flags() -> None:
    parser = build_demo_parser([])
    help_text = parser.format_help()
    assert "record-item" in help_text
    assert "close-item" in help_text
