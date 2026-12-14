"""SHACL validation of the Neo4j carve-out graph through an RDF projection."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import quote


_ROOT = Path(__file__).resolve().parents[2]
ONTOLOGY_PATH = _ROOT / "schema" / "carveout-ontology.ttl"
SHAPES_PATH = _ROOT / "schema" / "carveout-shapes.ttl"
_NAMESPACE = "https://splitwise-it.example/ontology/carveout#"

_NODE_CLASSES = {
    "Asset": "Asset",
    "TSAService": "TSAService",
    "Licence": "Licence",
}
_PROPERTY_NAMES = {
    "id": "id",
    "name": "name",
    "type": "assetType",
    "owner": "owner",
    "criticality": "criticality",
    "users": "users",
    "sensitive": "sensitive",
    "effort_weeks": "effortWeeks",
    "build_effort_weeks": "buildEffortWeeks",
    "wave": "wave",
    "strategy": "strategy",
    "planned_completion": "plannedCompletion",
    "function": "function",
    "hosting": "hosting",
    "service": "service",
    "provider": "provider",
    "start_date": "startDate",
    "end_date": "endDate",
    "monthly_cost": "monthlyCost",
    "extendable": "extendable",
    "extension_months": "extensionMonths",
    "vendor": "vendor",
    "product": "product",
    "transferable": "transferable",
    "annual_cost": "annualCost",
    "notice_period_days": "noticePeriodDays",
}
_INTEGER_PROPERTIES = {
    ("Asset", "criticality"),
    ("Asset", "users"),
    ("Asset", "effort_weeks"),
    ("Asset", "build_effort_weeks"),
    ("Asset", "wave"),
    ("TSAService", "extension_months"),
    ("Licence", "notice_period_days"),
}
_BOOLEAN_PROPERTIES = {
    ("Asset", "sensitive"),
    ("TSAService", "extendable"),
    ("Licence", "transferable"),
}
_DECIMAL_PROPERTIES = {
    ("TSAService", "monthly_cost"),
    ("Licence", "annual_cost"),
}
_DATE_PROPERTIES = {
    ("TSAService", "start_date"),
    ("TSAService", "end_date"),
    ("Licence", "end_date"),
}
_RELATIONSHIPS = {
    "CALLS": "calls",
    "READS_FROM": "readsFrom",
    "WRITES_TO": "writesTo",
    "HOSTED_ON": "hostedOn",
    "AUTHENTICATES_VIA": "authenticatesVia",
    "CONNECTS_VIA": "connectsVia",
    "COVERED_BY_TSA": "coveredByTSA",
    "LICENSED_UNDER": "licensedUnder",
}


def _rdf_modules():
    try:
        from rdflib import BNode, Graph, Literal, Namespace, RDF, URIRef, XSD
        from pyshacl import validate
    except ImportError as exc:
        raise ImportError(
            "OWL/SHACL validation requires RDFLib and pySHACL. "
            "Install them with: pip install -e '.[neo4j]'"
        ) from exc
    return BNode, Graph, Literal, Namespace, RDF, URIRef, XSD, validate


def _node_class(labels: Iterable[str]) -> str | None:
    return next((_NODE_CLASSES[label] for label in labels if label in _NODE_CLASSES), None)


def _literal(value: Any, node_class: str, property_name: str, Literal: Any, XSD: Any):
    if value is None:
        return None
    key = (node_class, property_name)
    if key in _INTEGER_PROPERTIES and isinstance(value, int) and not isinstance(value, bool):
        return Literal(value, datatype=XSD.integer)
    if key in _BOOLEAN_PROPERTIES and isinstance(value, bool):
        return Literal(value, datatype=XSD.boolean)
    if key in _DECIMAL_PROPERTIES:
        try:
            return Literal(Decimal(str(value)), datatype=XSD.decimal)
        except (InvalidOperation, ValueError):
            return Literal(value)
    if key in _DATE_PROPERTIES and isinstance(value, str):
        try:
            return Literal(date.fromisoformat(value), datatype=XSD.date)
        except ValueError:
            return Literal(value)
    return Literal(value)


def build_rdf_graph(
    node_records: Iterable[Mapping[str, Any]],
    relationship_records: Iterable[Mapping[str, Any]],
):
    """Project Neo4j node and relationship records into the OWL vocabulary."""
    BNode, Graph, Literal, Namespace, RDF, URIRef, XSD, _ = _rdf_modules()
    graph = Graph()
    vocab = Namespace(_NAMESPACE)
    resources: dict[tuple[str, str], Any] = {}
    for record in node_records:
        labels = record.get("labels", ())
        properties = record.get("properties", {})
        node_class = _node_class(labels)
        if node_class is None:
            continue
        node_id = properties.get("id")
        resource = (
            URIRef(f"{_NAMESPACE}{node_class}/{quote(str(node_id), safe='')}")
            if node_id is not None
            else BNode()
        )
        if node_id is not None:
            resources[(node_class, str(node_id))] = resource
        graph.add((resource, RDF.type, vocab[node_class]))
        if node_class == "Asset":
            asset_subclass = {
                "application": "Application",
                "datastore": "DataStore",
                "infrastructure": "Infrastructure",
            }.get(properties.get("type"))
            if asset_subclass:
                graph.add((resource, RDF.type, vocab[asset_subclass]))
        for property_name, value in properties.items():
            vocab_name = _PROPERTY_NAMES.get(property_name)
            if vocab_name is None:
                continue
            term = _literal(value, node_class, property_name, Literal, XSD)
            if term is not None:
                graph.add((resource, vocab[vocab_name], term))
    for record in relationship_records:
        relationship_name = _RELATIONSHIPS.get(str(record.get("type", "")))
        if relationship_name is None:
            continue
        source_class = _node_class(record.get("source_labels", ()))
        target_class = _node_class(record.get("target_labels", ()))
        source_properties = record.get("source_properties", {})
        target_properties = record.get("target_properties", {})
        source = resources.get((source_class, str(source_properties.get("id"))))
        target = resources.get((target_class, str(target_properties.get("id"))))
        if source is not None and target is not None:
            graph.add((source, vocab[relationship_name], target))
    return graph


def validate_rdf_graph(data_graph: Any) -> dict[str, Any]:
    """Validate an RDF projection against the checked-in OWL ontology and SHACL shapes."""
    _, Graph, _, _, RDF, URIRef, _, validate = _rdf_modules()
    ontology = Graph().parse(ONTOLOGY_PATH, format="turtle")
    shapes = Graph().parse(SHAPES_PATH, format="turtle")
    conforms, report_graph, report_text = validate(
        data_graph,
        shacl_graph=shapes,
        ont_graph=ontology,
        inference="none",
        abort_on_first=False,
    )
    sh = "http://www.w3.org/ns/shacl#"
    results = []
    for result in report_graph.subjects(RDF.type, URIRef(f"{sh}ValidationResult")):
        results.append({
            "focus_node": str(report_graph.value(result, URIRef(f"{sh}focusNode")) or ""),
            "path": str(report_graph.value(result, URIRef(f"{sh}resultPath")) or ""),
            "severity": str(report_graph.value(result, URIRef(f"{sh}resultSeverity")) or ""),
            "message": str(report_graph.value(result, URIRef(f"{sh}resultMessage")) or ""),
        })
    return {
        "conforms": bool(conforms),
        "violation_count": len(results),
        "results": results,
        "report": str(report_text),
    }


def validate_neo4j_records(
    node_records: Iterable[Mapping[str, Any]],
    relationship_records: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate records read from Neo4j against the carve-out semantic model."""
    return validate_rdf_graph(build_rdf_graph(node_records, relationship_records))
