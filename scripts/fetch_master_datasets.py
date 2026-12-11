"""Fetch and cache open BOM, WTO/ITC FTA, and tariff reference datasets via Playwright & HTTP."""

import json
import pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
BOM_DIR = ROOT / "backend" / "data" / "raw" / "bom_datasets"
WTO_DIR = ROOT / "backend" / "data" / "raw" / "wto"


def download_via_browser(ctx, url: str, dest_path: pathlib.Path, timeout_ms: int = 45000) -> bool:
    page = ctx.new_page()
    try:
        with page.expect_download(timeout=timeout_ms) as dl_info:
            try:
                page.goto(url, timeout=timeout_ms)
            except Exception as nav_err:
                if "Download is starting" not in str(nav_err):
                    raise
        dl = dl_info.value
        dl.save_as(str(dest_path))
        print(f"Downloaded {dest_path.name}: {dest_path.stat().st_size} bytes")
        return dest_path.stat().st_size > 0
    except Exception as exc:
        print(f"Download failed for {url}: {exc}")
        return False
    finally:
        page.close()


def main() -> None:
    BOM_DIR.mkdir(parents=True, exist_ok=True)
    WTO_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(accept_downloads=True)

        # 1. Figshare 11306792 Disassembly BOM Excel workbooks
        for fname, url in [
            ("Disassembly_Detail_June2020.xlsx", "https://ndownloader.figshare.com/files/22858376"),
            ("Product_Bill_of_Materials_June2020.xlsx", "https://ndownloader.figshare.com/files/22858379"),
        ]:
            dest = BOM_DIR / fname
            if not dest.exists() or dest.stat().st_size < 10000:
                download_via_browser(ctx, url, dest, timeout_ms=60000)

        # 2. WTO RTA complete Excel list
        wto_dest = WTO_DIR / "WTO_AllRTAs.xlsx"
        if not wto_dest.exists() or wto_dest.stat().st_size < 10000:
            download_via_browser(ctx, "https://rtais.wto.org/UI/ExportAllRTAList.aspx", wto_dest, timeout_ms=45000)

        b.close()


if __name__ == "__main__":
    main()
