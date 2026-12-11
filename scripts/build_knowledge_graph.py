"""Rebuild the Neo4j / embedded Knowledge Graph from database records."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.database.session import SessionLocal, init_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        summary = rebuild_knowledge_graph(db)
        print("Knowledge Graph rebuilt:", summary)
    finally:
        db.close()


if __name__ == "__main__":
    main()
