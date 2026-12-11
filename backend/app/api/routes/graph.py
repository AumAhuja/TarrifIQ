"""Knowledge Graph exploration endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.knowledge_graph.graph_queries import query_product_graph
from app.knowledge_graph.neo4j_client import graph_client

router = APIRouter(prefix="/graph", tags=["Knowledge Graph"])


@router.get("")
def api_get_full_graph(limit_nodes: int = Query(180, ge=10, le=500)):
    return graph_client.get_full_graph(limit_nodes=limit_nodes)


@router.get("/product/{product_id}")
def api_get_product_graph(product_id: str):
    return query_product_graph(product_id)


@router.get("/node/{node_id:path}")
def api_get_node_subgraph(node_id: str, depth: int = Query(2, ge=1, le=4)):
    return graph_client.get_subgraph_for_node(node_id, depth=depth)


@router.post("/rebuild")
def api_rebuild_graph(db: Session = Depends(get_db)):
    summary = rebuild_knowledge_graph(db)
    return {"status": "rebuilt", "backend": graph_client.mode, **summary}
