"""Application assembly: registry, migrations, store opening."""

from __future__ import annotations

from pathlib import Path

from sortmark.audit import AUDIT_MIGRATION
from sortmark.domain_carbon import register_carbon
from sortmark.domain_collections import register_collections
from sortmark.domain_commercial import register_commercial
from sortmark.domain_compliance import register_compliance
from sortmark.domain_contracts import register_contracts
from sortmark.domain_core import register_core
from sortmark.domain_energy import register_energy
from sortmark.domain_env import register_env
from sortmark.domain_ewaste import register_ewaste
from sortmark.domain_finance import register_finance
from sortmark.domain_fire import register_fire
from sortmark.domain_fleet import register_fleet
from sortmark.domain_glass import register_glass
from sortmark.domain_inbound import register_inbound
from sortmark.domain_lab import register_lab
from sortmark.domain_logistics import register_logistics
from sortmark.domain_maintenance import register_maintenance
from sortmark.domain_metals import register_metals
from sortmark.domain_ops import register_ops
from sortmark.domain_organics import register_organics
from sortmark.domain_packaging import register_packaging
from sortmark.domain_paper import register_paper
from sortmark.domain_people import register_people
from sortmark.domain_planning import register_planning
from sortmark.domain_plastics import register_plastics
from sortmark.domain_procurement import register_procurement
from sortmark.domain_quality import register_quality
from sortmark.domain_rdf import register_rdf
from sortmark.domain_residual import register_residual
from sortmark.domain_safety import register_safety
from sortmark.domain_services import register_services
from sortmark.domain_stock import register_stock
from sortmark.domain_textiles import register_textiles
from sortmark.domain_timber import register_timber
from sortmark.domain_tyres import register_tyres
from sortmark.domain_warehouse import register_warehouse
from sortmark.domain_water import register_water
from sortmark.schema_carbon import CARBON_MIGRATIONS
from sortmark.schema_collections import COLLECTIONS_MIGRATIONS
from sortmark.schema_commercial import COMMERCIAL_MIGRATIONS
from sortmark.schema_compliance import COMPLIANCE_MIGRATIONS
from sortmark.schema_contracts import CONTRACT_MIGRATIONS
from sortmark.schema_core import CORE_MIGRATIONS
from sortmark.schema_energy import ENERGY_MIGRATIONS
from sortmark.schema_env import ENV_MIGRATIONS
from sortmark.schema_ewaste import EWASTE_MIGRATIONS
from sortmark.schema_finance import FINANCE_MIGRATIONS
from sortmark.schema_fire import FIRE_MIGRATIONS
from sortmark.schema_fleet import FLEET_MIGRATIONS
from sortmark.schema_glass import GLASS_MIGRATIONS
from sortmark.schema_inbound import INBOUND_MIGRATIONS
from sortmark.schema_lab import LAB_MIGRATIONS
from sortmark.schema_logistics import LOGISTICS_MIGRATIONS
from sortmark.schema_maintenance import MAINTENANCE_MIGRATIONS
from sortmark.schema_metals import METALS_MIGRATIONS
from sortmark.schema_ops import OPS_MIGRATIONS
from sortmark.schema_organics import ORGANICS_MIGRATIONS
from sortmark.schema_packaging import PACKAGING_MIGRATIONS
from sortmark.schema_paper import PAPER_MIGRATIONS
from sortmark.schema_people import PEOPLE_MIGRATIONS
from sortmark.schema_planning import PLANNING_MIGRATIONS
from sortmark.schema_plastics import PLASTICS_MIGRATIONS
from sortmark.schema_procurement import PROCUREMENT_MIGRATIONS
from sortmark.schema_quality import QUALITY_MIGRATIONS
from sortmark.schema_rdf import RDF_MIGRATIONS
from sortmark.schema_residual import RESIDUAL_MIGRATIONS
from sortmark.schema_safety import SAFETY_MIGRATIONS
from sortmark.schema_services import SERVICE_MIGRATIONS
from sortmark.schema_stock import STOCK_MIGRATIONS
from sortmark.schema_textiles import TEXTILES_MIGRATIONS
from sortmark.schema_timber import TIMBER_MIGRATIONS
from sortmark.schema_tyres import TYRES_MIGRATIONS
from sortmark.schema_warehouse import WAREHOUSE_MIGRATIONS
from sortmark.schema_water import WATER_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Migration, Store


def build_registry() -> SpecRegistry:
    registry = SpecRegistry()
    register_core(registry)
    register_ops(registry)
    register_quality(registry)
    register_stock(registry)
    register_people(registry)
    register_env(registry)
    register_commercial(registry)
    register_maintenance(registry)
    register_inbound(registry)
    register_logistics(registry)
    register_safety(registry)
    register_lab(registry)
    register_contracts(registry)
    register_energy(registry)
    register_finance(registry)
    register_services(registry)
    register_planning(registry)
    register_procurement(registry)
    register_fleet(registry)
    register_warehouse(registry)
    register_fire(registry)
    register_packaging(registry)
    register_collections(registry)
    register_compliance(registry)
    register_water(registry)
    register_organics(registry)
    register_residual(registry)
    register_carbon(registry)
    register_textiles(registry)
    register_glass(registry)
    register_metals(registry)
    register_plastics(registry)
    register_paper(registry)
    register_ewaste(registry)
    register_tyres(registry)
    register_timber(registry)
    register_rdf(registry)
    return registry


def all_migrations() -> tuple[Migration, ...]:
    return (
        AUDIT_MIGRATION,
        *CORE_MIGRATIONS,
        *OPS_MIGRATIONS,
        *QUALITY_MIGRATIONS,
        *STOCK_MIGRATIONS,
        *PEOPLE_MIGRATIONS,
        *ENV_MIGRATIONS,
        *COMMERCIAL_MIGRATIONS,
        *MAINTENANCE_MIGRATIONS,
        *INBOUND_MIGRATIONS,
        *LOGISTICS_MIGRATIONS,
        *SAFETY_MIGRATIONS,
        *LAB_MIGRATIONS,
        *CONTRACT_MIGRATIONS,
        *ENERGY_MIGRATIONS,
        *FINANCE_MIGRATIONS,
        *SERVICE_MIGRATIONS,
        *PLANNING_MIGRATIONS,
        *PROCUREMENT_MIGRATIONS,
        *FLEET_MIGRATIONS,
        *WAREHOUSE_MIGRATIONS,
        *FIRE_MIGRATIONS,
        *PACKAGING_MIGRATIONS,
        *COLLECTIONS_MIGRATIONS,
        *COMPLIANCE_MIGRATIONS,
        *WATER_MIGRATIONS,
        *ORGANICS_MIGRATIONS,
        *RESIDUAL_MIGRATIONS,
        *CARBON_MIGRATIONS,
        *TEXTILES_MIGRATIONS,
        *GLASS_MIGRATIONS,
        *METALS_MIGRATIONS,
        *PLASTICS_MIGRATIONS,
        *PAPER_MIGRATIONS,
        *EWASTE_MIGRATIONS,
        *TYRES_MIGRATIONS,
        *TIMBER_MIGRATIONS,
        *RDF_MIGRATIONS,
    )


def open_store(path: str | Path) -> Store:
    store = Store(path)
    store.migrate(all_migrations())
    return store
