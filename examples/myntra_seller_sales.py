"""
Myntra Partners — SJIT Orders Report Scheduler + Downloader

Flow:
  1. Login via email + password (no OTP — Myntra uses session-based auth)
  2. Navigate to Operational Reports
  3. Set filters: MYNTRA → SJIT → SJIT_Orders_Report
  4. Select date range via custom calendar widget (yesterday, 15 days back)
  5. Generate report → poll download page → download → upload to S3
"""

import asyncio
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import nest_asyncio
from playwright.async_api import async_playwright

from core.stealth_browser import launch_stealth_browser
from core.calendar_utils import select_date_range
from core.storage import get_s3_client, upload_to_s3

# --- Config ---
MYNTRA_EMAIL    = os.environ["MYNTRA_SJIT_EMAIL"]
MYNTRA_PASSWORD = os.environ["MYNTRA_SJIT_PASSWORD"]

S3_ENDPOINT  = os.environ["S3_ENDPOINT"]
S3_ACCESS    = os.environ["S3_ACCESS_KEY"]
S3_SECRET    = os.environ["S3_SECRET_KEY"]
S3_BUCKET    = os.environ["S3_BUCKET"]
S3_PREFIX    = "raw/myntra/sjit_orders/"

DOWNLOAD_DIR = "./downloads/myntra"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)


async def login(page):
    await page.goto("https://partners.myntrainfo.com/", wait_until="domcontentloaded")
    await page.wait_for_timeout(3000)

    login_btn = page.get_by_role("button", name=re.compile("login", re.IGNORECASE)).first

    for attempt in range(3):
        try:
            await login_btn.click(timeout=15000)
            break
        except Exception as e:
            print(f"Login button click failed (attempt {attempt + 1}): {e}")
            if attempt < 2:
                await page.reload(wait_until="domcontentloaded")
            else:
                raise

    await page.get_by_role("button", name="Use Email And Password").click()
    await page.wait_for_timeout(2000)
    await page.get_by_label("Email").fill(MYNTRA_EMAIL)
    await page.wait_for_timeout(1000)
    await page.get_by_label("Password").nth(0).fill(MYNTRA_PASSWORD)
    await page.wait_for_timeout(1000)
    await page.get_by_role("button", name="LOG IN").click()
    await page.wait_for_timeout(3000)

    try:
        await page.get_by_text("Don't Allow").click(timeout=3000)
    except Exception:
        pass

    print("Login complete")


async def schedule_sjit_orders_report(page):
    await page.goto("https://partners.myntrainfo.com/Reports/ops-reports")
    await page.wait_for_timeout(2000)

    try:
        await page.get_by_text("Don't Allow").click(timeout=3000)
    except Exception:
        pass

    # Filter: Store type → MYNTRA
    await page.get_by_role("combobox").nth(0).click()
    await page.wait_for_timeout(1500)
    await page.get_by_role("option", name="MYNTRA").click()
    await page.wait_for_timeout(1500)

    # Filter: Partner type → SJIT
    await page.get_by_role("combobox").nth(1).click()
    await page.wait_for_timeout(1500)
    await page.get_by_role("option", name="SJIT (Seller Inv. in WH").click()
    await page.wait_for_timeout(1500)

    # Report type → SJIT_Orders_Report
    await page.get_by_role("combobox").nth(2).click()
    await page.wait_for_timeout(1500)
    await page.get_by_role("option", name="SJIT_Orders_Report").click()
    await page.wait_for_timeout(1500)

    # Apply date range via calendar widget
    await select_date_range(page, days_back=15)

    await page.get_by_role("button", name="GENERATE REPORT").click()
    await page.wait_for_timeout(2000)
    print("Report generation triggered")


async def download_ready_report(page) -> str:
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    start = (datetime.now() - timedelta(days=16)).strftime("%Y-%m-%d")
    date_range = f"{start} - {yesterday}"

    row_xpath = f"//tr[td[contains(text(), 'SJIT_Orders_Report')] and td[contains(text(), '{date_range}')]]"

    while True:
        try:
            row = await page.wait_for_selector(row_xpath, timeout=10000)
            download_btn = await row.query_selector(
                ".//div[contains(@class,'bold') and text()='DOWNLOAD']"
            )
            await download_btn.click()
            break
        except Exception:
            print("Report not ready yet, retrying...")
            await asyncio.sleep(5)

    # Grab whichever SJIT_Orders_Report CSV landed in the last 5 minutes
    await asyncio.sleep(10)
    candidates = sorted(
        Path(DOWNLOAD_DIR).glob("*SJIT_Orders_Report*.csv"),
        key=lambda f: f.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError("Downloaded report file not found")

    today = datetime.now().strftime("%Y-%m-%d")
    final_path = f"{DOWNLOAD_DIR}/myntra_sjit_orders_{today}.csv"
    candidates[0].rename(final_path)
    print(f"Saved report as: {final_path}")
    return final_path


async def main():
    s3 = get_s3_client(S3_ENDPOINT, S3_ACCESS, S3_SECRET)

    async with async_playwright() as playwright:
        browser, context, page = await launch_stealth_browser(playwright, headless=True)
        try:
            await login(page)
            await schedule_sjit_orders_report(page)
            local_file = await download_ready_report(page)
            today = datetime.now().strftime("%Y-%m-%d")
            s3_key = f"{S3_PREFIX}myntra_sjit_orders_{today}.csv"
            upload_to_s3(s3, local_file, S3_BUCKET, s3_key, delete_local=True)
        finally:
            await context.close()
            await browser.close()


if __name__ == "__main__":
    nest_asyncio.apply()
    asyncio.run(main())
