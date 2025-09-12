"""Domain command registration for the Sortmark CLI parser.

Kept apart from :mod:`sortmark.cli`, which owns the permission
map, the parser skeleton and the entry point.
"""

from __future__ import annotations

import argparse

from sortmark.cli_carbon import add_carbon_commands
from sortmark.cli_collections import add_collections_commands
from sortmark.cli_compliance import add_compliance_commands
from sortmark.cli_contracts import add_contract_commands
from sortmark.cli_core import add_core_commands
from sortmark.cli_domain import add_domain_commands
from sortmark.cli_energy import add_energy_commands
from sortmark.cli_ewaste import add_ewaste_commands
from sortmark.cli_finance import add_finance_commands
from sortmark.cli_fire import add_fire_commands
from sortmark.cli_fleet import add_fleet_commands
from sortmark.cli_glass import add_glass_commands
from sortmark.cli_inbound import add_inbound_commands
from sortmark.cli_lab import add_lab_commands
from sortmark.cli_logistics import add_logistics_commands
from sortmark.cli_maintenance import add_maintenance_commands
from sortmark.cli_metals import add_metals_commands
from sortmark.cli_ops import add_ops_commands
from sortmark.cli_organics import add_organics_commands
from sortmark.cli_packaging import add_packaging_commands
from sortmark.cli_paper import add_paper_commands
from sortmark.cli_planning import add_planning_commands
from sortmark.cli_plastics import add_plastics_commands
from sortmark.cli_procurement import add_procurement_commands
from sortmark.cli_rdf import add_rdf_commands
from sortmark.cli_residual import add_residual_commands
from sortmark.cli_safety import add_safety_commands
from sortmark.cli_services import add_services_commands
from sortmark.cli_textiles import add_textiles_commands
from sortmark.cli_timber import add_timber_commands
from sortmark.cli_tyres import add_tyres_commands
from sortmark.cli_warehouse import add_warehouse_commands
from sortmark.cli_water import add_water_commands


def register_domain_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Attach every domain command group to the parser."""
    add_core_commands(subparsers)
    add_domain_commands(subparsers)
    add_ops_commands(subparsers)
    add_maintenance_commands(subparsers)
    add_inbound_commands(subparsers)
    add_logistics_commands(subparsers)
    add_safety_commands(subparsers)
    add_lab_commands(subparsers)
    add_contract_commands(subparsers)
    add_energy_commands(subparsers)
    add_finance_commands(subparsers)
    add_services_commands(subparsers)
    add_planning_commands(subparsers)
    add_procurement_commands(subparsers)
    add_fleet_commands(subparsers)
    add_warehouse_commands(subparsers)
    add_fire_commands(subparsers)
    add_packaging_commands(subparsers)
    add_collections_commands(subparsers)
    add_compliance_commands(subparsers)
    add_water_commands(subparsers)
    add_organics_commands(subparsers)
    add_residual_commands(subparsers)
    add_carbon_commands(subparsers)
    add_textiles_commands(subparsers)
    add_glass_commands(subparsers)
    add_metals_commands(subparsers)
    add_plastics_commands(subparsers)
    add_paper_commands(subparsers)
    add_ewaste_commands(subparsers)
    add_tyres_commands(subparsers)
    add_timber_commands(subparsers)
    add_rdf_commands(subparsers)
