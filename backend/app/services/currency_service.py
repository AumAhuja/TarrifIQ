"""Currency normalization service supporting INR, USD, GBP, and CNY."""

from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
import requests
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database.models import CurrencyRate

SUPPORTED_CURRENCIES = {"INR", "USD", "GBP", "CNY", "EUR"}
FX_ENDPOINTS = [
    ("ECB / Frankfurter FX Reference API", "https://api.frankfurter.dev/v1/latest?base=USD&symbols=INR,GBP,CNY,EUR"),
    ("Open ExchangeRate-API", "https://open.er-api.com/v6/latest/USD"),
]


def refresh_fx_rates(db: Session) -> Dict:
    """Fetch official live reference exchange rates for USD -> INR, GBP, CNY."""
    now = datetime.now(timezone.utc)
    last_err = None
    for src_name, url in FX_ENDPOINTS:
        try:
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            rate_date = (data.get("date") or data.get("time_last_update_utc") or now.strftime("%Y-%m-%d"))[:16]
            rates = data.get("rates") or {}
            if not rates:
                continue
            saved = []
            for quote in ["INR", "GBP", "CNY", "EUR"]:
                if quote in rates:
                    val = float(rates[quote])
                    db.add(
                        CurrencyRate(
                            base_currency="USD",
                            quote_currency=quote,
                            rate=val,
                            rate_date=rate_date,
                            source_name=src_name,
                            source_url=url,
                            retrieved_at=now,
                        )
                    )
                    saved.append({"pair": f"USD/{quote}", "rate": val, "rate_date": rate_date})
            db.add(
                CurrencyRate(
                    base_currency="USD",
                    quote_currency="USD",
                    rate=1.0,
                    rate_date=rate_date,
                    source_name="Identity Base Currency",
                    source_url=url,
                    retrieved_at=now,
                )
            )
            db.commit()
            return {"success": True, "source": src_name, "rate_date": rate_date, "rates": saved}
        except Exception as exc:
            last_err = str(exc)
    return {"success": False, "error": last_err}


def get_latest_usd_rates(db: Session) -> Tuple[Dict[str, float], Optional[str], Optional[str]]:
    rates: Dict[str, float] = {"USD": 1.0}
    rate_date: Optional[str] = None
    source_name: Optional[str] = None
    rows = (
        db.query(CurrencyRate)
        .filter(CurrencyRate.base_currency == "USD")
        .order_by(desc(CurrencyRate.retrieved_at))
        .all()
    )
    for row in rows:
        qc = (row.quote_currency or "").upper()
        if qc and qc not in rates:
            rates[qc] = row.rate
            rate_date = rate_date or row.rate_date
            source_name = source_name or row.source_name
    return rates, rate_date, source_name


def convert_amount(
    db: Session,
    amount: float,
    from_currency: str,
    to_currency: str,
) -> Optional[float]:
    f_curr = (from_currency or "").upper()
    t_curr = (to_currency or "").upper()
    if f_curr == t_curr:
        return float(amount)
    rates, _, _ = get_latest_usd_rates(db)
    if f_curr not in rates or t_curr not in rates:
        return None
    usd_val = float(amount) / rates[f_curr]
    return round(usd_val * rates[t_curr], 4)


def list_current_rates(db: Session) -> List[CurrencyRate]:
    rows = []
    for curr in ["INR", "GBP", "CNY", "USD"]:
        row = (
            db.query(CurrencyRate)
            .filter(CurrencyRate.base_currency == "USD", CurrencyRate.quote_currency == curr)
            .order_by(desc(CurrencyRate.retrieved_at))
            .first()
        )
        if row:
            rows.append(row)
    return rows
