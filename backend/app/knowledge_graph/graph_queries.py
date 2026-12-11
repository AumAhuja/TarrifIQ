"""Multi-hop Knowledge Graph query helpers explaining compliance qualification paths."""

from typing import Any, Dict, List
from app.knowledge_graph.neo4j_client import KnowledgeGraphClient, graph_client


def query_product_graph(product_or_bom_id: str, client: KnowledgeGraphClient = graph_client) -> Dict[str, Any]:
    """
    Retrieve multi-hop subgraph:
    Product -> BOM -> Components -> Origins/HS -> TradeAgreement -> RulesOfOrigin -> TariffRate.
    """
    full = client.get_full_graph(limit_nodes=500)
    nodes_by_id = {n["id"]: n for n in full["nodes"]}

    candidates = [
        product_or_bom_id,
        f"product:{product_or_bom_id}",
        f"bom:{product_or_bom_id}",
        f"hs:{product_or_bom_id}",
    ]
    target_id = next((c for c in candidates if c in nodes_by_id), None)
    if not target_id:
        prod_nodes = [n for n in full["nodes"] if n["label"] == "Product"]
        target_id = prod_nodes[0]["id"] if prod_nodes else None

    if not target_id:
        return {
            "backend": full["backend"],
            "neo4j_error": full.get("neo4j_error"),
            "root_id": product_or_bom_id,
            "nodes": full["nodes"],
            "edges": full["edges"],
            "qualification_paths": [],
        }

    subgraph = client.get_subgraph_for_node(target_id, depth=4)
    paths: List[str] = []
    for edge in subgraph["edges"]:
        if edge["type"] == "CONTAINS":
            cnode = nodes_by_id.get(edge["target"], {})
            props = cnode.get("properties", {})
            paths.append(
                f"BOM contains '{props.get('name')}' (HS {props.get('hs_code') or 'unknown'}) — "
                f"origin: {props.get('origin_status')}, cost: {props.get('cost')} {props.get('currency')}"
            )
        elif edge["type"] == "APPLIES_RULE":
            rnode = nodes_by_id.get(edge["target"], {})
            rprops = rnode.get("properties", {})
            paths.append(
                f"Evaluated against {rprops.get('rule_id')} ({rprops.get('rule_type')}): {rprops.get('legal_text')}"
            )

    subgraph["qualification_paths"] = paths
    return subgraph
