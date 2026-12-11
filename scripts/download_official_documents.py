"""CLI script to download official UK-India CETA documents and verify checksums."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.documents.evidence_manager import download_uk_india_ceta_bundle


def main() -> None:
    print("Downloading UK-India CETA official documents from GOV.UK...")
    manifest = download_uk_india_ceta_bundle()
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
