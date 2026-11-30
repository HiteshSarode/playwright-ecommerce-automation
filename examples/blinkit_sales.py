"""
Blinkit Partner — Daily Sales Report Extractor

Blinkit's partner portal applies stronger bot detection than Amazon/Flipkart/Myntra.
The standard stealth browser context gets blocked at login regardless of patches.

Solution: persistent context. Log in once manually (headless=False), session is saved
to USER_DATA_DIR, and all future headless runs reuse it without triggering login.

First-time setup (run once):
    Set HEADLESS=false in env, run this script, log in manually in the browser window.
    Close the browser. USER_DATA_DIR now holds a valid session.

Subsequent runs (daily via Airflow):
    HEADLESS=true — session is reused, no login required.

Flow:
  1. Launch persistent context with saved session
  2. Navigate to partner portal — if session expired, raise with re-setup instructions
  3. Navigate to Reports → Sales
  4. Select yesterday's date range
  5. Download CSV → upload to S3 → delete local copy
"""

import asyncio
import os
from datetime import datetime, timedelta

import nest_asyncio
from playwright.async_api import async_playwright

from core.stealth_browser import launch_persistent_stealth_browser
from core.storage import get_s3_client, upload_to_s3

# --- Config ---
S3_ENDPOINT  = os.environ["S3_ENDPOINT"]
S3_ACCESS    = os.environ["S3_ACCESS_KEY"]
S3_SECRET    = os.environ["S3_SECRET_KEY"]
S3_BUCKET    = os.environ["S3_BUCKET"]
S3_PREFIX    = "raw/blinkit/sales/"

HEADLESS      = os.environ.get("HEADLESS", "true").lower() != "false"
USER_DATA_DIR = "./sessions/blinkit"
DOWNLOAD_DIR  = "./downloads/blinkit"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
os.makedirs(USER_DATA_DIR, exist_ok=True)

PORTAL_URL    = "https://partner.blinkit.com"
SESSION_CHECK_SELECTOR = '[data-testid="dashboard-header"], .partner-dashboard, nav.sidebar'


async def verify_session(page) -> bool:
    """Returns True if the saved session is still valid (already logged in)."""
    await page.goto(PORTAL_URL, wait_until="domcontentloaded", timeout=30000)
    await page.wait_for_timeout(3000)

    # If redirected to login, session has expired
    if "login" in page.url or "signin" in page.url:
        return False

    try:
        await page.wait_for_selector(SESSION_CHECK_SELECTOR, timeout=10000)
        return True
    except Exception:
        return False


async def download_sales_report(page) -> str:
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    await page.get_by_role("link", name="Reports").click()
    await page.wait_for_timeout(2000)

    await page.get_by_role("link", name="Sales").click()
    await page.wait_for_timeout(2000)

    # Set date range to yesterday
    date_input = page.locator('input[placeholder*="date"], input[type="date"]').first
    await date_input.fill(yesterday)
    await page.wait_for_timeout(1000)

    apply_btn = page.locator('button:has-text("Apply"), button:has-text("Search")')
    if await apply_btn.is_visible():
        await apply_btn.click()
        await page.wait_for_timeout(3000)

    save_path = f"{DOWNLOAD_DIR}/blinkit_sales_{yesterday}.csv"

    async with page.expect_download(timeout=60000) as dl_info:
        await page.get_by_role("button", name="Download").click()
    download = await dl_info.value
    await download.save_as(save_path)
    print(f"Downloaded: {save_path}")
    return save_path


async def main():
    s3 = get_s3_client(S3_ENDPOINT, S3_ACCESS, S3_SECRET)

    async with async_playwright() as playwright:
        context, page = await launch_persistent_stealth_browser(
            playwright, USER_DATA_DIR, headless=HEADLESS
        )
        try:
            session_valid = await verify_session(page)

            if not session_valid:
                if HEADLESS:
                    raise RuntimeError(
                        "Blinkit session expired. Re-run with HEADLESS=false to log in manually "
                        "and refresh the session in USER_DATA_DIR."
                    )
                # headless=False: user logs in manually, session is saved, exit
                print("Browser open — log in manually, then close the browser window.")
                print("Session will be saved to:", USER_DATA_DIR)
                input("Press Enter after you have logged in and the dashboard is visible...")
                print("Session saved. Future runs will use headless=True.")
                return

            yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            local_file = await download_sales_report(page)
            s3_key = f"{S3_PREFIX}blinkit_sales_{yesterday}.csv"
            upload_to_s3(s3, local_file, S3_BUCKET, s3_key, content_type="text/csv", delete_local=True)
            print(f"Uploaded to S3: {s3_key}")

        finally:
            await context.close()


if __name__ == "__main__":
    nest_asyncio.apply()
    asyncio.run(main())
