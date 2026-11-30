"""
Amazon Vendor Central — Daily Sales Report Extractor

Flow:
  1. Login with email + password
  2. Handle OTP sent to registered email
  3. Navigate to Retail Analytics, trigger CSV export
  4. Poll "Manage Downloads" until report is ready
  5. Download → upload to S3 → delete local copy
"""

import asyncio
import os
from datetime import datetime, timedelta
from urllib.parse import unquote

import nest_asyncio
from playwright.async_api import async_playwright

from core.stealth_browser import launch_stealth_browser
from core.otp_handler import get_otp_from_email
from core.storage import get_s3_client, upload_to_s3

# --- Config (load from env in production) ---
VENDOR_EMAIL    = os.environ["VENDOR_EMAIL"]
VENDOR_PASSWORD = os.environ["VENDOR_PASSWORD"]
OTP_EMAIL       = os.environ["OTP_EMAIL"]
OTP_PASSWORD    = os.environ["OTP_EMAIL_PASSWORD"]

S3_ENDPOINT  = os.environ["S3_ENDPOINT"]
S3_ACCESS    = os.environ["S3_ACCESS_KEY"]
S3_SECRET    = os.environ["S3_SECRET_KEY"]
S3_BUCKET    = os.environ["S3_BUCKET"]
S3_PREFIX    = "raw/amazon/vendor_sales/"

DOWNLOAD_DIR = "./downloads/amazon"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)


async def login(page):
    await page.goto("https://www.vendorcentral.in/")
    await page.wait_for_timeout(5000)

    await page.get_by_label("Enter mobile number or email").fill(VENDOR_EMAIL)
    await page.get_by_role("button", name="Continue").click()
    await page.get_by_label("Password").fill(VENDOR_PASSWORD)
    await page.get_by_role("button", name="Sign in").click()
    await page.wait_for_timeout(10000)

    for _ in range(6):
        otp = get_otp_from_email(OTP_EMAIL, OTP_PASSWORD, subject_keyword="amazon.in:")
        if otp and len(otp) == 6:
            await page.locator("#input-box-otp").fill(otp)
            await page.get_by_role("button", name="Submit code").click()
            print("OTP submitted")
            break
        await asyncio.sleep(5)

    await page.wait_for_load_state("networkidle")
    print("Login complete")


async def download_sales_report(page) -> str:
    report_date = (datetime.today() - timedelta(days=3)).strftime("%Y-%m-%d")

    # Build direct URL with date params — avoids fragile calendar clicks
    base_url = "https://www.vendorcentral.in/retail-analytics/dashboard/sales"
    url = f"{base_url}?daily-day={report_date}&daily-peroid={report_date}to{datetime.today().strftime('%Y-%m-%d')}&time-period=daily"

    await page.goto(url)
    await page.wait_for_timeout(20000)
    await page.get_by_text("Apply").click()
    await page.wait_for_timeout(2000)
    await page.get_by_role("button", name="csv").click()
    await page.wait_for_timeout(20000)
    await page.get_by_text("Manage Downloads", exact=True).click()
    await page.wait_for_timeout(20000)

    # Report name format: Sales_ASIN_Manufacturing_Retail_India_Daily_D-M-YYYY_D-M-YYYY
    d = "-".join(str(int(p)) for p in datetime.strptime(report_date, "%Y-%m-%d").strftime("%d-%m-%Y").split("-"))
    target_name = f"Sales_ASIN_Manufacturing_Retail_India_Daily_{d}_{d}"
    print(f"Waiting for report: {target_name}")

    while True:
        try:
            row = page.get_by_role("row").filter(has_text=target_name).first
            await row.wait_for(timeout=10000)
            link = row.get_by_role("link", name="Download")
            href = await link.get_attribute("href")
            if not href:
                raise Exception("No href found")

            filename = unquote(href).split("filename=")[-1].replace('"', '').split("/")[-1]
            save_path = f"{DOWNLOAD_DIR}/amazon_vendor_sales_{report_date}.csv"

            async with page.expect_download() as dl_info:
                await page.evaluate("url => window.open(url, '_blank')", href)
            download = await dl_info.value
            await download.save_as(save_path)
            print(f"Downloaded: {save_path}")
            return save_path

        except Exception as e:
            print(f"Report not ready yet ({e}), retrying...")
            await asyncio.sleep(5)


async def main():
    s3 = get_s3_client(S3_ENDPOINT, S3_ACCESS, S3_SECRET)

    async with async_playwright() as playwright:
        browser, context, page = await launch_stealth_browser(playwright, headless=True)
        try:
            await login(page)
            local_file = await download_sales_report(page)
            report_date = (datetime.today() - timedelta(days=3)).strftime("%Y-%m-%d")
            s3_key = f"{S3_PREFIX}amazon_vendor_sales_{report_date}.csv"
            upload_to_s3(s3, local_file, S3_BUCKET, s3_key, delete_local=True)
        finally:
            await context.close()
            await browser.close()


if __name__ == "__main__":
    nest_asyncio.apply()
    asyncio.run(main())
