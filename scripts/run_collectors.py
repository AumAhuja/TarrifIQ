"""CLI script to execute all country tariff collectors on demand."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.database.session import SessionLocal, init_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.services.tariff_service import refresh_tariff_for_route


def main() -> None:
    hs_code = sys.argv[1] if len(sys.argv) > 1 else "850760"
    init_db()
    db = SessionLocal()
    try:
        for imp, exp in [("GB", "IN"), ("US", "IN"), ("IN", "GB"), ("CN", "IN")]:
            res = refresh_tariff_for_route(db, importing_country=imp, exporting_country=exp, hs_code=hs_code)
            print(f"{exp}->{imp} ({hs_code}): status={res['status']} saved={res.get('records_saved', 0)}")
        rebuild_knowledge_graph(db)
    finally:
        db.close()


if __name__ == "__main__":
    main()
