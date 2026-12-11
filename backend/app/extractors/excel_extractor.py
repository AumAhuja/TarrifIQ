"""Excel & CSV extraction using Pandas and OpenPyXL."""

from pathlib import Path
from typing import Any, Dict, List
import pandas as pd


def extract_tabular_file(file_path: str | Path) -> Dict[str, List[Dict[str, Any]]]:
    """Read CSV or XLSX/XLS sheets into dictionaries keyed by sheet name."""
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".csv":
        df = pd.read_csv(path, dtype=str).fillna("")
        return {"Sheet1": df.to_dict(orient="records")}

    if suffix in {".xlsx", ".xls"}:
        sheets = pd.read_excel(path, sheet_name=None, dtype=str, engine="openpyxl" if suffix == ".xlsx" else None)
        result: Dict[str, List[Dict[str, Any]]] = {}
        for sheet_name, df in sheets.items():
            cleaned = df.fillna("")
            result[str(sheet_name)] = cleaned.to_dict(orient="records")
        return result

    raise ValueError(f"Unsupported tabular file format: {suffix}")
