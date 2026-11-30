"""
Flipkart Seller Hub — Earn More / Growth Report Extractor

Flow:
  1. Login with persistent context (saves session → fewer OTP challenges on repeat runs)
  2. Handle OTP if session is expired
  3. Navigate Growth → Earn More
  4. Request report → poll until download button appears (up to 20 min)
  5. Download → upload to S3 → delete local copy
"""

import asyncio
import os
from datetime import datetime

import nest_asyncio
from playwright.async_api import async_playwright

from core.stealth_browser import launch_persistent_stealth_browser
from core.otp_handler import get_otp_from_email
from core.storage import get_s3_client, upload_to_s3

# --- Config ---
SELLER_EMAIL    = os.environ["FLIPKART_EMAIL"]
SELLER_PASSWORD = os.environ["FLIPKART_PASSWORD"]
OTP_EMAIL       = os.environ["OTP_EMAIL"]
OTP_PASSWORD    = os.environ["OTP_EMAIL_PASSWORD"]

S3_ENDPOINT  = os.environ["S3_ENDPOINT"]
S3_ACCESS    = os.environ["S3_ACCESS_KEY"]
S3_SECRET    = os.environ["S3_SECRET_KEY"]
S3_BUCKET    = os.environ["S3_BUCKET"]
S3_PREFIX    = "raw/flipkart/earn_more/"

USER_DATA_DIR = "./sessions/flipkart"
DOWNLOAD_DIR  = "./downloads/flipkart"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
os.makedirs(USER_DATA_DIR, exist_ok=True)


async def login(context, page):
    await page.goto("https://seller.flipkart.com/")
    await page.wait_for_timeout(10000)

    await page.get_by_role("button", name="Login").first.click()
    await page.get_by_placeholder("Username or phone number or email").fill(SELLER_EMAIL)
    await page.get_by_role("button", name="Next").click()
    await page.get_by_placeholder("Enter password").fill(SELLER_PASSWORD)
    await page.locator("//button[@data-testid='button']//span[text()='Login']").click()
    await page.wait_for_timeout(15000)

    # OTP may or may not appear depending on session state
    try:
        await page.wait_for_selector(
            "//input[@aria-label='Please enter verification code. Digit 1']",
            timeout=20000
        )
        otp_input = await page.query_selector(
            "//input[@aria-label='Please enter verification code. Digit 1']"
        )
        for _ in range(6):
            otp = get_otp_from_email(OTP_EMAIL, OTP_PASSWORD, subject_keyword="Flipkart Account -")
            if otp and len(otp) == 6:
                await otp_input.type(otp)
                print("OTP entered")
                break
            await asyncio.sleep(5)
    except Exception:
        print("No OTP prompt — session still valid")

    await page.wait_for_timeout(5000)
    print("Login complete")


async def download_earn_more_report(page) -> str:
    await page.locator('[data-testid="trigger-menu-nav-menu-Growth"]').click()
    await page.wait_for_timeout(2000)

    try:
        dont_allow = page.locator("button:has-text(\"Don't allow\")")
        if await dont_allow.is_visible(timeout=3000):
            await dont_allow.click()
    except Exception:
        pass

    await page.get_by_text("Earn More").click()
    await page.wait_for_timeout(3000)

    request_btn = page.locator('button:has-text("Request Listings Report")')
    if await request_btn.is_visible():
        await request_btn.click()
        print("Report generation requested")

    # Poll until download button appears (report generation can take up to 20 min)
    download_btn = page.locator('button:has-text("Download Listings Report")')
    max_wait, interval, waited = 1200, 10, 0
    while waited < max_wait:
        if await download_btn.is_visible():
            break
        print(f"Waiting for report... {waited}s elapsed")
        await asyncio.sleep(interval)
        waited += interval
    else:
        raise TimeoutError("Report did not become available within 20 minutes")

    today = datetime.now().strftime("%Y-%m-%d")
    save_path = f"{DOWNLOAD_DIR}/flipkart_earn_more_{today}.xlsx"

    async with page.expect_download() as dl_info:
        await download_btn.click()
    download = await dl_info.value
    await download.save_as(save_path)
    print(f"Downloaded: {save_path}")
    return save_path


async def main():
    s3 = get_s3_client(S3_ENDPOINT, S3_ACCESS, S3_SECRET)

    async with async_playwright() as playwright:
        context, page = await launch_persistent_stealth_browser(
            playwright, USER_DATA_DIR, headless=True
        )
        try:
            await login(context, page)
            local_file = await download_earn_more_report(page)
            today = datetime.now().strftime("%Y-%m-%d")
            s3_key = f"{S3_PREFIX}flipkart_earn_more_{today}.xlsx"
            upload_to_s3(s3, local_file, S3_BUCKET, s3_key, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", delete_local=True)
        finally:
            await context.close()


if __name__ == "__main__":
    nest_asyncio.apply()
    asyncio.run(main())
