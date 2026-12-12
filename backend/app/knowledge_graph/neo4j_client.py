"""Neo4j client with resilient local graph store fallback when Neo4j server is offline."""

import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional
from neo4j import GraphDatabase

from app.config.settings import DATA_DIR, get_settings

FALLBACK_GRAPH_PATH = DATA_DIR / "processed" / "graph_fallback.json"


class KnowledgeGraphClient:
    """Manages Neo4j Bolt connections and an equivalent local persistent graph store."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._driver = None
        self.mode = "uninitialized"
        self.last_error: Optional[str] = None
        self._lock = threading.RLock()
        self._local_graph: Dict[str, Any] = {"nodes": {}, "edges": []}
        self._edge_map: Dict[str, Dict[str, Any]] = {}
        self._load_local_graph()

    def _load_local_graph(self) -> None:
        FALLBACK_GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
        if FALLBACK_GRAPH_PATH.exists():
            try:
                loaded = json.loads(FALLBACK_GRAPH_PATH.read_text(encoding="utf-8"))
                self._local_graph = loaded if isinstance(loaded, dict) else {"nodes": {}, "edges": []}
                self._edge_map = {e["key"]: e for e in self._local_graph.get("edges", []) if isinstance(e, dict) and "key" in e}
            except Exception:
                self._local_graph = {"nodes": {}, "edges": []}
                self._edge_map = {}

    def _save_local_graph(self) -> None:
        with self._lock:
            FALLBACK_GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
            self._local_graph["edges"] = list(self._edge_map.values())
            FALLBACK_GRAPH_PATH.write_text(
                json.dumps(self._local_graph, ensure_ascii=False, default=str),
                encoding="utf-8",
            )

    def connect(self) -> bool:
        if not self.settings.NEO4J_ENABLED:
            self.mode = "embedded_fallback"
            self.last_error = "NEO4J_ENABLED=false; using local graph store."
            return False
        try:
            self._driver = GraphDatabase.driver(
                self.settings.NEO4J_URI,
                auth=(self.settings.NEO4J_USER, self.settings.NEO4J_PASSWORD),
                connection_timeout=1.5,
                connection_acquisition_timeout=2.0,
            )
            self._driver.verify_connectivity()
            self.mode = "neo4j"
            self.last_error = None
            return True
        except Exception as exc:
            if self._driver is not None:
                try:
                    self._driver.close()
                except Exception:
                    pass
            self._driver = None
            self.mode = "embedded_fallback"
            self.last_error = f"Neo4j unreachable at {self.settings.NEO4J_URI}: {exc}"
            return False

    def is_neo4j_connected(self, reconnect: bool = False) -> bool:
        if self._driver is None:
            return self.connect() if reconnect else False
        try:
            self._driver.verify_connectivity()
            self.mode = "neo4j"
            return True
        except Exception:
            self.mode = "embedded_fallback"
            return False

    def clear_graph(self) -> None:
        with self._lock:
            self._local_graph = {"nodes": {}, "edges": []}
            self._edge_map = {}
            self._save_local_graph()
        if self.is_neo4j_connected() and self._driver is not None:
            with self._driver.session(database=self.settings.NEO4J_DATABASE) as session:
                session.run("MATCH (n) DETACH DELETE n")

    def upsert_node(self, node_id: str, label: str, properties: Dict[str, Any]) -> None:
        clean_props = {k: v for k, v in properties.items() if v is not None}
        clean_props["node_id"] = node_id
        with self._lock:
            self._local_graph["nodes"][node_id] = {
                "id": node_id,
                "label": label,
                "properties": clean_props,
            }
        if self.mode == "neo4j" and self._driver is not None:
            safe_label = "".join(ch for ch in label if ch.isalnum() or ch == "_")
            cypher = f"MERGE (n:{safe_label} {{node_id: $node_id}}) SET n += $props"
            with self._driver.session(database=self.settings.NEO4J_DATABASE) as session:
                session.run(cypher, node_id=node_id, props=clean_props)

    def upsert_edge(
        self,
        source_id: str,
        target_id: str,
        rel_type: str,
        properties: Optional[Dict[str, Any]] = None,
    ) -> None:
        props = {k: v for k, v in (properties or {}).items() if v is not None}
        edge_key = f"{source_id}|{rel_type}|{target_id}"
        with self._lock:
            self._edge_map[edge_key] = {
                "key": edge_key,
                "source": source_id,
                "target": target_id,
                "type": rel_type,
                "properties": props,
            }

        if self.mode == "neo4j" and self._driver is not None:
            safe_rel = "".join(ch for ch in rel_type if ch.isalnum() or ch == "_")
            cypher = (
                f"MATCH (a {{node_id: $src}}), (b {{node_id: $dst}}) "
                f"MERGE (a)-[r:{safe_rel}]->(b) SET r += $props"
            )
            with self._driver.session(database=self.settings.NEO4J_DATABASE) as session:
                session.run(cypher, src=source_id, dst=target_id, props=props)

    def flush(self) -> None:
        self._save_local_graph()

    def get_full_graph(self, limit_nodes: int = 200) -> Dict[str, Any]:
        self._load_local_graph()
        nodes = list(self._local_graph["nodes"].values())[:limit_nodes]
        node_ids = {n["id"] for n in nodes}
        edges = [e for e in self._local_graph["edges"] if e["source"] in node_ids and e["target"] in node_ids]
        return {
            "backend": self.mode,
            "neo4j_error": self.last_error,
            "node_count": len(nodes),
            "edge_count": len(edges),
            "nodes": nodes,
            "edges": edges,
        }

    def get_subgraph_for_node(self, root_id: str, depth: int = 2) -> Dict[str, Any]:
        self._load_local_graph()
        nodes_map = self._local_graph["nodes"]
        all_edges = self._local_graph["edges"]

        if root_id not in nodes_map:
            return {"backend": self.mode, "root_id": root_id, "nodes": [], "edges": []}

        visited = {root_id}
        frontier = {root_id}
        for _ in range(max(1, depth)):
            next_frontier = set()
            for edge in all_edges:
                if edge["source"] in frontier and edge["target"] not in visited:
                    visited.add(edge["target"])
                    next_frontier.add(edge["target"])
                if edge["target"] in frontier and edge["source"] not in visited:
                    visited.add(edge["source"])
                    next_frontier.add(edge["source"])
            frontier = next_frontier

        nodes = [nodes_map[nid] for nid in visited if nid in nodes_map]
        edges = [e for e in all_edges if e["source"] in visited and e["target"] in visited]
        return {
            "backend": self.mode,
            "neo4j_error": self.last_error,
            "root_id": root_id,
            "nodes": nodes,
            "edges": edges,
        }


graph_client = KnowledgeGraphClient()
