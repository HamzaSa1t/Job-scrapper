"""Selenium driver setup, CAPTCHA handling, and element resolution utilities."""
from __future__ import annotations

import os
import random
import time

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Edge/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
]

CAPTCHA_SIGNALS_CSS = [
    "iframe[src*='recaptcha']",
    "iframe[src*='hcaptcha']",
    "div.captcha-container",
    "[class*='captcha']",
    "[id*='captcha']",
]

CAPTCHA_SIGNALS_XPATH = [
    "//*[contains(translate(text(),'CAPTCHA','captcha'),'captcha')]",
    "//*[contains(text(),'robot')]",
    "//*[contains(text(),'verify you')]",
    "//*[contains(text(),'unusual traffic')]",
]


class SelectorNotFoundError(Exception):
    pass


DEBUG_PORT = 9222


def build_driver(attach: bool = False) -> webdriver.Chrome:
    """
    Build a Chrome WebDriver.

    attach=False (default): launch a new Chrome instance with a dedicated profile.
        Will be detected by Google OAuth as "automated browser".

    attach=True: attach to an already-running Chrome that was launched manually
        with --remote-debugging-port=9222. Bypasses Google's automation block
        because Chrome was user-launched.
    """
    opts = Options()

    if attach:
        opts.add_experimental_option("debuggerAddress", f"127.0.0.1:{DEBUG_PORT}")
        service = Service(ChromeDriverManager().install())
        return webdriver.Chrome(service=service, options=opts)

    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    opts.add_argument(f"--user-agent={random.choice(USER_AGENTS)}")
    opts.add_argument("--window-size=1400,900")

    profile_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".chrome_profile")
    opts.add_argument(f"--user-data-dir={profile_dir}")

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=opts)

    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    })
    return driver


def resolve_element(driver: webdriver.Chrome, candidates: list[tuple], timeout: int = 15):
    """Try each (strategy, selector) candidate in order; return first found element."""
    sub_timeout = max(3, timeout // len(candidates))
    for strategy, value in candidates:
        by = By.CSS_SELECTOR if strategy == "css" else By.XPATH
        try:
            return WebDriverWait(driver, sub_timeout).until(
                EC.presence_of_element_located((by, value))
            )
        except TimeoutException:
            continue
    tried = [(s, v) for s, v in candidates]
    raise SelectorNotFoundError(f"None of {len(candidates)} candidates found within {timeout}s: {tried}")


def resolve_elements(driver: webdriver.Chrome, candidates: list[tuple], timeout: int = 15) -> list:
    """Return all elements matching first successful candidate selector."""
    sub_timeout = max(3, timeout // len(candidates))
    for strategy, value in candidates:
        by = By.CSS_SELECTOR if strategy == "css" else By.XPATH
        try:
            WebDriverWait(driver, sub_timeout).until(
                EC.presence_of_element_located((by, value))
            )
            return driver.find_elements(by, value)
        except TimeoutException:
            continue
    return []


def check_and_handle_captcha(driver: webdriver.Chrome) -> None:
    if not _captcha_present(driver):
        return
    print("\n[captcha] CAPTCHA detected. Please solve it in the browser, then press Enter here...")
    input()
    time.sleep(random.uniform(2, 4))
    if _captcha_present(driver):
        print("[captcha] CAPTCHA still present. Press Enter again when solved...")
        input()
        time.sleep(random.uniform(1, 3))


def _captcha_present(driver: webdriver.Chrome) -> bool:
    for sel in CAPTCHA_SIGNALS_CSS:
        try:
            if driver.find_elements(By.CSS_SELECTOR, sel):
                return True
        except Exception:
            pass
    for xpath in CAPTCHA_SIGNALS_XPATH:
        try:
            if driver.find_elements(By.XPATH, xpath):
                return True
        except Exception:
            pass
    return False
