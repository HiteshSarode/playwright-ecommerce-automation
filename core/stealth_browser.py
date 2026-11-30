import asyncio
from playwright.async_api import async_playwright, Browser, BrowserContext, Page


async def launch_stealth_browser(playwright, headless: bool = True) -> tuple[Browser, BrowserContext, Page]:
    """
    Launches Chromium with anti-detection patches applied.

    Amazon Vendor Central and Myntra Partners fingerprint the browser via
    navigator.webdriver, plugins, and WebGL — this config bypasses those checks.
    Not sufficient for Flipkart (use launch_persistent_stealth_browser) or
    Blinkit (blocked outright regardless of patches).
    """
    browser = await playwright.chromium.launch(
        headless=headless,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-web-security",
            "--disable-features=VizDisplayCompositor",
        ]
    )

    context = await browser.new_context(
        accept_downloads=True,
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/115.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1920, "height": 1080},
        locale="en-IN",
        timezone_id="Asia/Kolkata",
    )

    page = await context.new_page()

    # Patch navigator properties that headless Chrome exposes differently from real Chrome
    await page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    await page.add_init_script("Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});")
    await page.add_init_script("Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});")
    await page.add_init_script("""
        const getParameter = WebGLRenderingContext.prototype.getParameter;
        WebGLRenderingContext.prototype.getParameter = function(parameter) {
            if (parameter === 37445) return 'Intel Inc.';
            if (parameter === 37446) return 'Intel Iris OpenGL Engine';
            return getParameter(parameter);
        };
    """)
    await page.add_init_script("""
        navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications'
                ? Promise.resolve({ state: Notification.permission })
                : window.navigator.permissions.query(parameters)
        );
    """)

    return browser, context, page


async def launch_persistent_stealth_browser(playwright, user_data_dir: str, headless: bool = True) -> tuple[BrowserContext, Page]:
    """
    Launches a persistent browser context that saves session cookies between runs.

    Two use cases:
    - Flipkart Seller Hub: standard stealth context works for login, but re-login every
      run triggers extra OTP challenges. Persistent context skips OTP on repeat runs.
    - Blinkit Partner: standard stealth context is blocked outright (stronger bot detection).
      Persistent context is the only bypass — log in once with headless=False, then all
      subsequent headless runs reuse the saved session in user_data_dir without logging in.

    First-time setup for Blinkit (run once manually):
        context, page = await launch_persistent_stealth_browser(playwright, "./sessions/blinkit", headless=False)
        # Log in manually in the browser window that opens, then close it.
        # The session is saved to user_data_dir. All future headless runs reuse it.
    """
    context = await playwright.chromium.launch_persistent_context(
        user_data_dir=user_data_dir,
        headless=headless,
        accept_downloads=True,
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/115.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1280, "height": 800},
        locale="en-US",
        timezone_id="Asia/Kolkata",
    )

    page = context.pages[0] if context.pages else await context.new_page()

    await page.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
        Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
        Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
        Object.defineProperty(navigator, 'productSub', {get: () => '20030107'});
        const getParameter = WebGLRenderingContext.prototype.getParameter;
        WebGLRenderingContext.prototype.getParameter = function(parameter) {
            if (parameter === 37445) return 'Intel Inc.';
            if (parameter === 37446) return 'Intel Iris OpenGL Engine';
            return getParameter(parameter);
        };
    """)

    return context, page
