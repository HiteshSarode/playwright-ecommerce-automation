# playwright-ecommerce-automation

Playwright-based ETL automation for extracting daily sales, inventory, and ad reports from Indian e-commerce marketplace portals — Amazon Vendor Central, Flipkart Seller Hub, and Myntra Partners.

Built as a production migration from Selenium, achieving **85% fewer pipeline failures** and **70–80% faster execution**.

---

## Why Playwright over Selenium

Our Selenium pipelines were brittle. XPath selectors broke on portal UI updates, `time.sleep()` calls caused both timeouts and unnecessary waits, and marketplace portals started detecting and blocking headless Chrome via `navigator.webdriver`.

Playwright solved all three:

| Problem | Selenium | Playwright |
|---|---|---|
| Flaky waits | `time.sleep(10)` everywhere | `wait_for_selector`, `wait_for_load_state` |
| Bot detection | Detected on Amazon VC, Myntra Partners | Patched via `add_init_script` (stealth context) |
| OTP-triggered re-detection | Flipkart re-challenges on every fresh login | Persistent context — session reused across runs |
| Aggressive bot detection | Blinkit blocks headless context entirely | Persistent context + one-time manual login |
| Download handling | Race conditions with file system polling | `expect_download()` context manager |
| OTP login | Manual or fragile polling | Async IMAP reader with retry |
| Cross-month calendar | Hardcoded index clicks | Dynamic month detection + chevron nav |

---

## Repository Structure

```
├── core/
│   ├── stealth_browser.py   # Anti-detection browser launch (standard + persistent context)
│   ├── calendar_utils.py    # Myntra custom calendar widget navigator
│   ├── otp_handler.py       # IMAP-based OTP extractor for email 2FA
│   └── storage.py           # S3-compatible upload/download utility
├── examples/
│   ├── amazon_vendor_sales.py    # Amazon Vendor Central daily sales
│   ├── flipkart_seller_sales.py  # Flipkart Seller Hub Earn More report
│   ├── myntra_seller_sales.py    # Myntra Partners SJIT Orders report
│   └── blinkit_sales.py          # Blinkit Partner daily sales (persistent session)
├── dags/
│   └── marketplace_etl_dag.py    # Airflow DAG — parallel daily extraction
└── requirements.txt
```

---

## Core Modules

### `stealth_browser.py`
Launches Chromium with patches that make headless Chrome indistinguishable from a real browser:
- Disables `AutomationControlled` feature flag
- Patches `navigator.webdriver`, `navigator.plugins`, `navigator.languages`
- Spoofs WebGL renderer strings (Intel GPU fingerprint)
- Overrides `permissions.query` to match real browser behavior

Two modes:
- `launch_stealth_browser` — standard context, sufficient for Amazon VC and Myntra
- `launch_persistent_stealth_browser` — persistent context with saved `user_data_dir`; used for Flipkart (avoids OTP re-challenges) and Blinkit (standard context is blocked outright — persistent + one-time manual login is the only bypass)

### `calendar_utils.py`
Handles Myntra Partners' non-standard dual-calendar date picker:
- Dynamically computes date range (yesterday − N days)
- Detects cross-month boundaries and navigates the calendar accordingly
- Selects dates in reverse order (end date first) as required by the widget

### `otp_handler.py`
IMAP-based OTP reader for portals that send 6-digit codes via email (Amazon VC, Flipkart):
- Searches unread inbox for subject keyword
- Extracts 6-digit code with regex
- Retries up to 6 times with 5-second intervals (OTP emails arrive with delay)

### `storage.py`
S3-compatible file utility (works with AWS S3 and MinIO):
- `upload_to_s3` — upload with content type, optional local cleanup
- `download_from_s3` — download to local path

---

## ETL Architecture

```
Playwright Extract → S3 raw/  →  Clean (Pandas)  →  S3 cleaned/  →  ClickHouse / Dashboard
```

Each extractor writes a dated CSV/XLSX to `raw/<platform>/` in S3.  
Downstream cleaning tasks read from S3, normalize columns, and load into ClickHouse.  
Airflow orchestrates the full pipeline on a daily schedule.

---

## Setup

```bash
pip install -r requirements.txt
playwright install chromium
```

Set environment variables before running:

```bash
export VENDOR_EMAIL=...
export VENDOR_PASSWORD=...
export OTP_EMAIL=...
export OTP_EMAIL_PASSWORD=...
export S3_ENDPOINT=...
export S3_ACCESS_KEY=...
export S3_SECRET_KEY=...
export S3_BUCKET=...
```

Run an extractor directly:

```bash
python examples/amazon_vendor_sales.py
python examples/flipkart_seller_sales.py
python examples/myntra_seller_sales.py
```

---

## Platforms Covered (production experience)

Amazon Vendor Central · Flipkart Seller Hub · Myntra Partners (SJIT + PPMP) · Blinkit · Swiggy Instamart · Zepto · AJIO · Unicommerce · Zoho OMS
