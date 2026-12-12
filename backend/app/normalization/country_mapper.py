"""Canonical country metadata, alias normalization, and 12 directional route definitions."""

from typing import Dict, List, Optional, Tuple

CORE_COUNTRIES: Dict[str, Dict[str, str]] = {
    "IN": {
        "iso2": "IN",
        "iso3": "IND",
        "name": "India",
        "customs_authority": "Central Board of Indirect Taxes and Customs (CBIC) / ICEGATE / DGFT",
        "primary_source_url": "https://www.icegate.gov.in/Webappl/Trade-Guide-on-Imports",
    },
    "CN": {
        "iso2": "CN",
        "iso3": "CHN",
        "name": "China",
        "customs_authority": "General Administration of Customs of the People's Republic of China (GACC) / MOF",
        "primary_source_url": "https://app.gjzwfw.gov.cn/jmopen/webapp/html5/jckspslPC/index.html",
    },
    "GB": {
        "iso2": "GB",
        "iso3": "GBR",
        "name": "United Kingdom",
        "customs_authority": "HM Revenue & Customs (HMRC) / Department for Business and Trade",
        "primary_source_url": "https://www.gov.uk/trade-tariff",
    },
    "US": {
        "iso2": "US",
        "iso3": "USA",
        "name": "United States",
        "customs_authority": "U.S. International Trade Commission (USITC) / U.S. CBP",
        "primary_source_url": "https://hts.usitc.gov/",
    },
}

EXTRA_COUNTRIES: Dict[str, str] = {
    "JP": "Japan",
    "JPN": "Japan",
    "DE": "Germany",
    "DEU": "Germany",
    "KR": "South Korea",
    "KOR": "South Korea",
    "VN": "Vietnam",
    "VNM": "Vietnam",
    "TW": "Taiwan",
    "TWN": "Taiwan",
    "FR": "France",
    "FRA": "France",
    "AU": "Australia",
    "AUS": "Australia",
    "AE": "United Arab Emirates",
    "ARE": "United Arab Emirates",
    "SG": "Singapore",
    "SGP": "Singapore",
    "CA": "Canada",
    "CAN": "Canada",
    "MX": "Mexico",
    "MEX": "Mexico",
}

ALIASES: Dict[str, str] = {
    "IN": "IN",
    "IND": "IN",
    "INDIA": "IN",
    "REPUBLIC OF INDIA": "IN",
    "CN": "CN",
    "CHN": "CN",
    "CHINA": "CN",
    "PRC": "CN",
    "PEOPLE'S REPUBLIC OF CHINA": "CN",
    "中国": "CN",
    "GB": "GB",
    "UK": "GB",
    "GBR": "GB",
    "UNITED KINGDOM": "GB",
    "GREAT BRITAIN": "GB",
    "BRITAIN": "GB",
    "XI": "GB",
    "NORTHERN IRELAND": "GB",
    "US": "US",
    "USA": "US",
    "UNITED STATES": "US",
    "UNITED STATES OF AMERICA": "US",
    "JP": "JP",
    "JPN": "JP",
    "JAPAN": "JP",
    "DE": "DE",
    "DEU": "DE",
    "GERMANY": "DE",
    "KR": "KR",
    "KOR": "KR",
    "SOUTH KOREA": "KR",
    "KOREA": "KR",
    "REPUBLIC OF KOREA": "KR",
    "VN": "VN",
    "VNM": "VN",
    "VIETNAM": "VN",
    "TW": "TW",
    "TWN": "TW",
    "TAIWAN": "TW",
    "SG": "SG",
    "SGP": "SG",
    "SINGAPORE": "SG",
    "AU": "AU",
    "AUS": "AU",
    "AUSTRALIA": "AU",
    "AE": "AE",
    "ARE": "AE",
    "UAE": "AE",
    "UNITED ARAB EMIRATES": "AE",
    "FR": "FR",
    "FRA": "FR",
    "FRANCE": "FR",
    "CA": "CA",
    "CAN": "CA",
    "CANADA": "CA",
    "MX": "MX",
    "MEX": "MX",
    "MEXICO": "MX",
    "IT": "IT",
    "ITA": "IT",
    "ITALY": "IT",
    "ES": "ES",
    "ESP": "ES",
    "SPAIN": "ES",
    "NL": "NL",
    "NLD": "NL",
    "NETHERLANDS": "NL",
    "MY": "MY",
    "MYS": "MY",
    "MALAYSIA": "MY",
    "TH": "TH",
    "THA": "TH",
    "THAILAND": "TH",
    "ID": "ID",
    "IDN": "ID",
    "INDONESIA": "ID",
    "PH": "PH",
    "PHL": "PH",
    "PHILIPPINES": "PH",
    "CH": "CH",
    "CHE": "CH",
    "SWITZERLAND": "CH",
}


_COUNTRY_PLACEHOLDERS = {"", "UNKNOWN", "N/A", "NA", "NONE", "NULL", "TBD", "MISSING", "-", "--", "?"}


def normalize_country_code(value: Optional[str]) -> Optional[str]:
    """Normalize a country name, ISO-2, or ISO-3 code to canonical ISO-2."""
    if not value:
        return None
    cleaned = value.strip().upper()
    if cleaned in _COUNTRY_PLACEHOLDERS:
        return None
    if cleaned in ALIASES:
        return ALIASES[cleaned]
    if len(cleaned) == 2 and cleaned.isalpha():
        return cleaned
    return cleaned


def normalize_jurisdiction(country_or_jurisdiction: Optional[str]) -> Optional[str]:
    """Distinguish UK jurisdictions ('GB' Great Britain vs 'XI' Northern Ireland) while keeping ISO-2."""
    if not country_or_jurisdiction:
        return None
    cleaned = country_or_jurisdiction.strip().upper()
    if cleaned in {"XI", "NORTHERN IRELAND", "UK(XI)"}:
        return "XI"
    if cleaned in {"GB", "UK", "GREAT BRITAIN", "UNITED KINGDOM"}:
        return "GB"
    return normalize_country_code(cleaned) or cleaned


def get_country_name(code: Optional[str]) -> str:
    if not code:
        return "Unknown"
    iso2 = normalize_country_code(code) or code.upper()
    if iso2 in CORE_COUNTRIES:
        return CORE_COUNTRIES[iso2]["name"]
    return EXTRA_COUNTRIES.get(iso2, iso2)


def get_all_directional_routes() -> List[Tuple[str, str]]:
    """Return all 12 directional trade routes (exporter -> importer) among IN, CN, GB, US."""
    codes = list(CORE_COUNTRIES.keys())
    return [(exp, imp) for exp in codes for imp in codes if exp != imp]


def list_supported_countries() -> List[Dict]:
    routes = get_all_directional_routes()
    result = []
    for iso2, meta in CORE_COUNTRIES.items():
        supported_routes = [f"{exp}->{imp}" for exp, imp in routes if exp == iso2 or imp == iso2]
        result.append({**meta, "supported_routes": supported_routes})
    return result
