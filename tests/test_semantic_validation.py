from pathlib import Path

from carveout.loader import load_portfolio
from carveout.semantic_validation import validate_neo4j_records


ROOT = Path(__file__).resolve().parents[1]


def _records(criticality=4, tsa_target="TSAService"):
    tsa_target_id = "TSA-01" if tsa_target == "TSAService" else "LIC-01"
    nodes = [
        {
            "labels": ["Asset"],
            "properties": {
                "id": "APP-01",
                "name": "Commerce",
                "type": "application",
                "owner": "carved_out",
                "criticality": criticality,
                "users": 12,
                "sensitive": False,
                "effort_weeks": 3,
                "build_effort_weeks": 0,
                "wave": 1,
                "strategy": "migrate",
                "planned_completion": "2027-03-01",
            },
        },
        {
            "labels": ["TSAService"],
            "properties": {
                "id": "TSA-01",
                "service": "Hosting",
                "provider": "Parent",
                "start_date": "2027-01-01",
                "end_date": "2027-12-31",
                "monthly_cost": 1250.0,
                "extendable": True,
                "extension_months": 3,
            },
        },
        {
            "labels": ["Licence"],
            "properties": {
                "id": "LIC-01",
                "vendor": "Vendor",
                "product": "Product",
                "end_date": "2027-12-31",
                "transferable": False,
                "annual_cost": 500.0,
                "notice_period_days": 30,
            },
        },
    ]
    relationships = [
        {
            "source_labels": ["Asset"],
            "source_properties": {"id": "APP-01"},
            "type": "COVERED_BY_TSA",
            "target_labels": [tsa_target],
            "target_properties": {"id": tsa_target_id},
        },
        {
            "source_labels": ["Asset"],
            "source_properties": {"id": "APP-01"},
            "type": "LICENSED_UNDER",
            "target_labels": ["Licence"],
            "target_properties": {"id": "LIC-01"},
        },
    ]
    return nodes, relationships


def test_shacl_validation_accepts_repository_example_portfolio():
    portfolio = load_portfolio(ROOT / "data" / "portfolio_v1.yaml")
    nodes = []
    relationships = []

    for asset in portfolio.assets:
        nodes.append({
            "labels": ["Asset"],
            "properties": {
                "id": asset.id,
                "name": asset.name,
                "type": asset.type.value,
                "owner": asset.owner.value,
                "criticality": asset.criticality,
                "users": asset.users,
                "function": asset.function or "",
                "hosting": asset.hosting or "",
                "sensitive": asset.sensitive,
                "effort_weeks": asset.effort_weeks,
                "build_effort_weeks": asset.build_effort_weeks,
                "wave": 0,
                "strategy": asset.exit_strategy.value if asset.exit_strategy else "",
                "planned_completion": "",
            },
        })
    for tsa in portfolio.tsa_services:
        nodes.append({
            "labels": ["TSAService"],
            "properties": {
                "id": tsa.id,
                "service": tsa.service,
                "provider": tsa.provider,
                "start_date": str(tsa.start_date),
                "end_date": str(tsa.end_date),
                "monthly_cost": tsa.monthly_cost,
                "extendable": tsa.extendable,
                "extension_months": tsa.extension_months,
            },
        })
    for licence in portfolio.licences:
        nodes.append({
            "labels": ["Licence"],
            "properties": {
                "id": licence.id,
                "vendor": licence.vendor,
                "product": licence.product,
                "end_date": str(licence.end_date),
                "transferable": licence.transferable,
                "annual_cost": licence.annual_cost,
                "notice_period_days": licence.notice_period_days,
            },
        })
    for relation in portfolio.relationships:
        relationships.append({
            "source_labels": ["Asset"],
            "source_properties": {"id": relation.source},
            "type": relation.type.value,
            "target_labels": ["Asset"],
            "target_properties": {"id": relation.target},
        })
    for asset in portfolio.assets:
        if asset.tsa_id:
            relationships.append({
                "source_labels": ["Asset"],
                "source_properties": {"id": asset.id},
                "type": "COVERED_BY_TSA",
                "target_labels": ["TSAService"],
                "target_properties": {"id": asset.tsa_id},
            })
        if asset.licence_id:
            relationships.append({
                "source_labels": ["Asset"],
                "source_properties": {"id": asset.id},
                "type": "LICENSED_UNDER",
                "target_labels": ["Licence"],
                "target_properties": {"id": asset.licence_id},
            })

    result = validate_neo4j_records(nodes, relationships)

    assert result["conforms"] is True, result["report"]


def test_shacl_validation_accepts_well_formed_carveout_graph():
    nodes, relationships = _records()

    result = validate_neo4j_records(nodes, relationships)

    assert result["conforms"] is True
    assert result["violation_count"] == 0


def test_shacl_validation_reports_invalid_asset_values_and_relationship_targets():
    nodes, relationships = _records(criticality=6, tsa_target="Licence")

    result = validate_neo4j_records(nodes, relationships)

    assert result["conforms"] is False
    assert result["violation_count"] >= 2
    assert any("criticality" in item["path"] for item in result["results"])
    assert any("coveredByTSA" in item["path"] for item in result["results"])
