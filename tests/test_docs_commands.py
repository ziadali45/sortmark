"""README and docs/commands.md stay in step with the real parser."""

import argparse
from pathlib import Path

from sortmark.app import build_registry
from sortmark.cli import COMMAND_PERMISSIONS, build_parser
from sortmark.domain_people import PERMISSIONS

ROOT = Path(__file__).resolve().parent.parent


def leaf_commands(parser: argparse.ArgumentParser, prefix: str = "") -> list[str]:
    leaves: list[str] = []
    has_subparsers = False
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            has_subparsers = True
            for name, subparser in action.choices.items():
                leaves.extend(leaf_commands(subparser, f"{prefix}{name} "))
    if not has_subparsers:
        leaves.append(prefix.strip())
    return leaves


def top_level_commands() -> list[str]:
    parser = build_parser()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return sorted(action.choices)
    raise AssertionError("parser has no subcommands")


def test_leaf_command_count_is_pinned() -> None:
    leaves = leaf_commands(build_parser())
    assert len(leaves) == 1749
    assert "plastic-bale transition" in leaves
    assert "plastics-report" in leaves
    assert "paper-bale transition" in leaves
    assert "paper-report" in leaves
    assert "device-intake transition" in leaves
    assert "ewaste-report" in leaves
    assert "facility add" in leaves
    assert "water-tank transition" in leaves
    assert "water-report" in leaves
    assert "windrow transition" in leaves
    assert "organics-report" in leaves
    assert "landfill-cell transition" in leaves
    assert "residual-report" in leaves
    assert "carbon-target transition" in leaves
    assert "carbon-report" in leaves
    assert "textile-target transition" in leaves
    assert "textiles-report" in leaves
    assert "cullet-lot transition" in leaves
    assert "glass-target transition" in leaves
    assert "glass-report" in leaves
    assert "metal-lot transition" in leaves
    assert "metal-target transition" in leaves
    assert "metals-report" in leaves
    assert "deduction transition" in leaves
    assert "movement transition" not in leaves  # movement has no status
    assert "accreditation transition" in leaves
    assert "return-line transition" not in leaves  # return-line has no status


def leaf_parsers(
    parser: argparse.ArgumentParser, prefix: str = ""
) -> list[tuple[str, argparse.ArgumentParser]]:
    leaves: list[tuple[str, argparse.ArgumentParser]] = []
    has_subparsers = False
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            has_subparsers = True
            for name, subparser in action.choices.items():
                leaves.extend(leaf_parsers(subparser, f"{prefix}{name} "))
    if not has_subparsers:
        leaves.append((prefix.strip(), parser))
    return leaves


def test_every_leaf_command_formats_help() -> None:
    leaves = leaf_parsers(build_parser())
    assert len(leaves) == 1749
    for name, parser in leaves:
        help_text = parser.format_help()
        assert name.split()[-1] in help_text, name
        assert "usage:" in help_text, name


def test_every_domain_command_has_a_permission() -> None:
    entities = set(build_registry().names())
    top = set(top_level_commands())
    # Entity groups fall back to record.read/record.write by action;
    # every other command must be mapped explicitly, never silently.
    assert top - entities == set(COMMAND_PERMISSIONS)
    assert set(COMMAND_PERMISSIONS.values()) <= set(PERMISSIONS)


def test_readme_mentions_every_top_level_command() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    missing = [name for name in top_level_commands() if f"`{name}`" not in readme]
    assert missing == []
    assert "1749 leaf commands" in readme


def test_commands_doc_mentions_every_top_level_command() -> None:
    doc = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    missing = [name for name in top_level_commands() if f"`{name}`" not in doc]
    assert missing == []
    assert "1749 leaf commands" in doc
