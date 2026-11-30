from datetime import datetime, timedelta
from playwright.async_api import Page


async def select_date_range(page: Page, days_back: int = 15) -> tuple[datetime, datetime]:
    """
    Selects a date range in Myntra Partners' custom calendar widget.

    The widget uses a non-standard dual-calendar picker where:
    - You click the 'from' input to open it
    - You must select end_date first, then start_date (reversed order)
    - If either date falls in the previous calendar month, you navigate back via chevron

    Returns the (start_date, end_date) that were selected.
    """
    today = datetime.now()
    end_date = today - timedelta(days=1)           # yesterday
    start_date = end_date - timedelta(days=days_back)
    current_month = today.month

    print(f"Selecting range: {start_date.strftime('%d-%b-%Y')} → {end_date.strftime('%d-%b-%Y')}")

    await page.click("//input[@id='from']")
    await page.wait_for_timeout(1000)

    # Widget expects end_date clicked first, then start_date
    for target_date in [end_date, start_date]:
        if target_date.month == current_month:
            await page.click(
                f"//div[contains(@class,'u-input-date-day') and @aria-hidden='false' and text()='{target_date.day}']"
            )
        else:
            # Navigate to previous month before selecting
            await page.locator("svg[data-icon='chevron-left']").nth(1).click()
            await page.wait_for_timeout(1000)
            await page.click(
                f"//div[contains(@class,'u-input-date-day') and @aria-hidden='false' and text()='{target_date.day}']"
            )
        await page.wait_for_timeout(1000)

    print("Date range selected.")
    return start_date, end_date
