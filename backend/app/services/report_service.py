"""Compliance report formatting and export helpers."""

from typing import Any, Dict
from app.database.models import ComplianceAnalysis


def format_compliance_report(analysis: ComplianceAnalysis) -> Dict[str, Any]:
    return {
        "report_title": f"TradeLens FTA & Tariff Compliance Report — {analysis.product_name}",
        "analysis_id": analysis.analysis_id,
        "generated_at": analysis.created_at.isoformat(),
        "trade_route": {
            "exporting_country": analysis.exporting_country,
            "importing_country": analysis.importing_country,
            "hs_code": analysis.hs_code,
        },
        "outcome": analysis.outcome,
        "agreement_id": analysis.agreement_id,
        "rule_applied_id": analysis.rule_applied_id,
        "rule_summary": analysis.rule_summary,
        "tariff_comparison": analysis.tariff_comparison,
        "rvc_result": analysis.rvc_result,
        "tariff_shift_result": analysis.tariff_shift_result,
        "process_check_result": analysis.process_check_result,
        "inputs_used": analysis.inputs_used,
        "missing_information": analysis.missing_information,
        "citations": analysis.citations,
        "explanation": analysis.explanation,
        "legal_disclaimer": analysis.legal_disclaimer,
    }
