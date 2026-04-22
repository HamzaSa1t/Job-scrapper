"""Apply the 3 filter stages (company size, location, job titles) on snov.io."""
from __future__ import annotations

import random
import time

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    ElementNotInteractableException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

COMPANY_SIZES = ["501-1000", "1001-5000", "5001-10000", "10001+"]

LOCATION_CANDIDATES = [
    "Jeddah, Makkah al Mukarramah, Saudi Arabia",
    "Jeddah, Saudi Arabia",
    "Jeddah",
]

# TESTING: single title to keep runs fast. Restore full list for production.
JOB_TITLES = [
    "Doctor",
]
# Full production list:
# JOB_TITLES = [
#     "Software Engineer", "AI", "Artificial Intelligence", "ML",
#     "Machine Learning", "Data Scientist", "Web Developer",
# ]


def apply_all_filters(driver, inspector) -> None:
    print("\n[filters] Applying job title filter...")
    _apply_job_titles(driver, inspector)
    _dismiss_open_dropdown(driver)
    time.sleep(random.uniform(2, 4))

    # Location goes BEFORE size (per spec). Don't call _dismiss_open_dropdown
    # after it — snov auto-closes after select, and any blur-click here can
    # clear the just-added Jeddah chip.
    print("[filters] Applying location filter...")
    _apply_location(driver, inspector)
    time.sleep(random.uniform(1.5, 2.5))

    print("[filters] Applying company size filter...")
    _apply_company_size(driver, inspector)
    _dismiss_open_dropdown(driver)
    time.sleep(random.uniform(2, 4))

    # Opening the size dropdown after location can cause snov to drop the
    # Jeddah chip. Verify and reapply once if needed.
    if not _location_chip_present(driver):
        print("[filters]   chip missing after size step — reapplying location once")
        _apply_location(driver, inspector)
        time.sleep(random.uniform(1.5, 2.5))

    print("[filters] Clicking Search button...")
    _click_search(driver, inspector)
    time.sleep(random.uniform(4, 7))

    print("[filters] Waiting for results to load...")
    _wait_for_results(driver)


def _location_chip_present(driver) -> bool:
    """Return True if a Jeddah location chip/tag is currently visible."""
    xpaths = [
        # Common chip/tag containers in snov filter rows
        "//*[contains(@class,'snov-filter__tag') and contains(normalize-space(.), 'Jeddah')]",
        "//*[contains(@class,'snov-filter__chip') and contains(normalize-space(.), 'Jeddah')]",
        "//*[contains(@class,'snov-filter__selected') and contains(normalize-space(.), 'Jeddah')]",
        # Fallback: any element inside the location filter block whose text contains Jeddah
        "//div[contains(@class,'snov-filter__block') and .//span[normalize-space(text())='Location']]"
        "//*[contains(normalize-space(.), 'Jeddah') and not(self::input)]",
    ]
    for xp in xpaths:
        try:
            for el in driver.find_elements(By.XPATH, xp):
                try:
                    if el.is_displayed():
                        return True
                except StaleElementReferenceException:
                    continue
        except Exception:
            continue
    return False


def _get_input(driver, inspector, key: str, timeout: int = 10):
    if key not in inspector.sel:
        return None
    strategy, value = inspector.sel[key]
    by = By.CSS_SELECTOR if strategy == "css" else By.XPATH
    # Use visibility (not clickable) — snov's size input is readonly so it can fail
    # the clickable check even though it's perfectly interactable via click.
    try:
        return WebDriverWait(driver, timeout).until(EC.visibility_of_element_located((by, value)))
    except TimeoutException:
        return None


def _dismiss_open_dropdown(driver, escape: bool = True) -> None:
    """Close any open filter dropdown so subsequent filters can reach their inputs.

    Pass `escape=False` for typeahead filters (Location) — ESCAPE there clears
    the just-selected chip in snov.io. For checkbox-style filters (Size) it's
    safe and helpful.
    """
    if escape:
        try:
            from selenium.webdriver.common.action_chains import ActionChains
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except Exception:
            pass
    try:
        # Click in a neutral spot — the page header — to lose focus
        header = driver.find_elements(By.CSS_SELECTOR, "header, .db-search__header, body")
        if header:
            try:
                header[0].click()
            except Exception:
                pass
    except Exception:
        pass
    time.sleep(random.uniform(0.4, 0.8))


def _apply_job_titles(driver, inspector) -> None:
    inp = _get_input(driver, inspector, "job_title_input")
    if not inp:
        print("[filters]   WARNING: job_title_input not found")
        return

    for title in JOB_TITLES:
        # Re-locate each time — dropdown opening may cause staleness
        inp = _get_input(driver, inspector, "job_title_input") or inp
        try:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", inp)
            inp.click()
        except (ElementClickInterceptedException, StaleElementReferenceException):
            try:
                driver.execute_script("arguments[0].click();", inp)
            except Exception:
                continue

        time.sleep(random.uniform(0.4, 0.8))
        for ch in title:
            inp.send_keys(ch)
            time.sleep(random.uniform(0.04, 0.12))

        time.sleep(random.uniform(1.0, 1.6))

        # Try to click an autocomplete match; fall back to pressing Enter
        if not _click_dropdown_option(driver, title):
            inp.send_keys(Keys.ENTER)
        print(f"[filters]   added title: '{title}'")
        time.sleep(random.uniform(0.9, 1.5))


def _apply_location(driver, inspector) -> None:
    # Two attempts — if the dropdown closed before we could click, re-open and retry.
    for attempt in (1, 2):
        inp = _get_input(driver, inspector, "location_input")
        if not inp:
            print("[filters]   WARNING: location_input not found")
            return

        try:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", inp)
            inp.click()
        except (ElementClickInterceptedException, StaleElementReferenceException):
            driver.execute_script("arguments[0].click();", inp)

        time.sleep(random.uniform(0.5, 0.9))

        # Clear any leftover text from a previous attempt
        try:
            inp.send_keys(Keys.CONTROL, "a")
            inp.send_keys(Keys.DELETE)
        except Exception:
            pass

        for ch in "Jeddah":
            inp.send_keys(ch)
            time.sleep(random.uniform(0.05, 0.12))

        # Wait for the autocomplete option to actually appear in the DOM (up to ~10s)
        target = _wait_for_location_option(driver, timeout=10)
        if not target:
            print(f"[filters]   attempt {attempt}: no Jeddah suggestion appeared in dropdown")
            time.sleep(random.uniform(1.5, 2.5))
            continue

        if _click_dropdown_option(driver, target):
            print(f"[filters]   selected location: '{target}'")
            return
        print(f"[filters]   attempt {attempt}: option appeared ('{target}') but click failed")

    print("[filters]   WARNING: location filter not applied after 2 attempts")


def _wait_for_location_option(driver, timeout: int = 10):
    """Poll the dropdown until a Jeddah option renders. Returns the text to click, or None."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for candidate in LOCATION_CANDIDATES:
            xp = (
                f"//div[contains(@class,'snov-filter__option-cnt') "
                f"and normalize-space(.)='{candidate}']"
            )
            try:
                els = driver.find_elements(By.XPATH, xp)
            except Exception:
                els = []
            for el in els:
                try:
                    if el.is_displayed():
                        return candidate
                except StaleElementReferenceException:
                    continue
        time.sleep(0.4)
    return None


def _apply_company_size(driver, inspector) -> None:
    # snov.io closes the Size dropdown after each pick — so re-open it between picks.
    for size_label in COMPANY_SIZES:
        inp = _get_input(driver, inspector, "company_size_input")
        if not inp:
            print("[filters]   WARNING: company_size_input not found")
            return
        try:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", inp)
            try:
                inp.click()
            except (ElementClickInterceptedException, ElementNotInteractableException, StaleElementReferenceException):
                driver.execute_script("arguments[0].click();", inp)
        except Exception:
            pass
        time.sleep(random.uniform(0.8, 1.4))

        if _click_dropdown_option(driver, size_label):
            print(f"[filters]   checked size '{size_label}'")
        else:
            print(f"[filters]   WARNING: size '{size_label}' not found in dropdown")
        time.sleep(random.uniform(0.5, 1.0))


def _click_dropdown_option(driver, text: str) -> bool:
    """Click an option in the currently-open snov.io dropdown matching `text`.

    snov.io dropdowns use: div.snov-filter__option > div.snov-filter__option-cnt
    The click handler lives on the inner `option-cnt` div — clicking the outer
    wrapper sometimes no-ops, especially right after scrollIntoView collapses
    the dropdown. So we target the inner element first.
    """
    # Try the inner option-cnt first (where the click handler actually lives),
    # then fall back to the outer wrapper.
    xpaths = [
        # Inner content div, exact match
        f"//div[contains(@class,'snov-filter__option-cnt') and normalize-space(.)='{text}']",
        # Inner content div, contains fallback (in case of <strong> highlight tags)
        f"//div[contains(@class,'snov-filter__option-cnt') and contains(normalize-space(.), '{text}')]",
        # Outer wrapper, exact
        f"//div[contains(@class,'snov-filter__option') and normalize-space(.)='{text}']",
        # Outer wrapper, contains
        f"//div[contains(@class,'snov-filter__option') and contains(normalize-space(.), '{text}')]",
    ]
    for xp in xpaths:
        try:
            elems = driver.find_elements(By.XPATH, xp)
        except Exception:
            continue
        for el in elems:
            try:
                if not el.is_displayed():
                    continue
                # Skip scrollIntoView — it can collapse snov's dropdown. JS click
                # works regardless of viewport position.
                try:
                    el.click()
                    return True
                except (ElementClickInterceptedException, ElementNotInteractableException, StaleElementReferenceException):
                    try:
                        driver.execute_script("arguments[0].click();", el)
                        return True
                    except Exception:
                        continue
            except Exception:
                continue
    return False


def _click_search(driver, inspector) -> None:
    # Always prefer the footer Search button — there are other "Search" modal buttons.
    candidates = [
        ("xpath", "//div[contains(@class,'db-search__footer')]//button[.//span[normalize-space(text())='Search']]"),
        ("css", "div.db-search__footer button.snv-btn"),
        ("xpath", "//button[.//span[normalize-space(text())='Search'] and not(ancestor::*[contains(@class,'modal')])]"),
    ]

    btn = None
    for strategy, value in candidates:
        by = By.CSS_SELECTOR if strategy == "css" else By.XPATH
        try:
            elems = driver.find_elements(by, value)
        except Exception:
            continue
        for e in elems:
            try:
                if e.is_displayed():
                    btn = e
                    break
            except StaleElementReferenceException:
                continue
        if btn:
            break

    if not btn:
        print("[filters]   WARNING: Search button not found")
        return

    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
        time.sleep(random.uniform(0.5, 1.0))
        try:
            btn.click()
            print("[filters]   Search clicked")
            return
        except (ElementClickInterceptedException, ElementNotInteractableException, StaleElementReferenceException):
            driver.execute_script("arguments[0].click();", btn)
            print("[filters]   Search clicked (via JS)")
    except Exception as e:
        print(f"[filters]   WARNING: Search click failed: {e}")


def _wait_for_results(driver, timeout: int = 30) -> None:
    # Wait for any spinner to disappear
    for sel in ["div[class*='spinner']", "div[class*='loader']", "div[class*='loading']"]:
        try:
            WebDriverWait(driver, 3).until(EC.invisibility_of_element_located((By.CSS_SELECTOR, sel)))
        except TimeoutException:
            pass
    # Give the result table a moment to render
    time.sleep(random.uniform(2, 4))
