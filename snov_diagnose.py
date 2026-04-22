"""Diagnostic tool — dumps the DOM at 3 critical moments to fix selector gaps:

  1. `dump_size_dropdown.html`  — after clicking the Company Size input (dropdown open)
  2. `dump_location_dropdown.html` — after typing 'Jeddah' in Location (suggestions open)
  3. `dump_after_search.html` — after filters + Search run (result rows + pagination visible)

Run:
    python snov_diagnose.py

Log in manually in the browser, press Enter, and the script does everything else.
"""
from __future__ import annotations

import os
import random
import time

from selenium.common.exceptions import ElementClickInterceptedException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from snov_client import build_driver, check_and_handle_captcha
from snov_filters import _apply_job_titles, _apply_location, _click_search, _dismiss_open_dropdown
from snov_parser import SnovInspector, dump_html

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET_URL = "https://app.snov.io/database-search/prospects"


def _dump(driver, name: str) -> None:
    path = os.path.join(HERE, name)
    dump_html(driver, path)


def _safe_click(driver, el) -> None:
    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        el.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", el)


def main() -> None:
    driver = build_driver()
    try:
        driver.get(TARGET_URL)
        print("\n[diagnose] Log into snov.io then press Enter...")
        input()
        check_and_handle_captcha(driver)

        inspector = SnovInspector()
        inspector.inspect_filters(driver)

        # === DUMP 1: Size dropdown open ===
        print("\n[diagnose] Opening Size dropdown...")
        size_inp = driver.find_element(By.CSS_SELECTOR, "input[placeholder='Choose number of employees']")
        _safe_click(driver, size_inp)
        time.sleep(random.uniform(1.5, 2.5))
        _dump(driver, "dump_size_dropdown.html")
        print("[diagnose] Saved dump_size_dropdown.html")

        # Close dropdown
        size_inp.send_keys(Keys.ESCAPE)
        time.sleep(1)
        driver.find_element(By.TAG_NAME, "body").click()
        time.sleep(1)

        # === DUMP 2: Location dropdown with 'Jeddah' typed ===
        print("[diagnose] Opening Location dropdown with 'Jeddah'...")
        loc_inp = driver.find_element(By.CSS_SELECTOR, "input[placeholder=\"Select prospect's location\"]")
        _safe_click(driver, loc_inp)
        time.sleep(random.uniform(0.5, 1.0))
        for ch in "Jeddah":
            loc_inp.send_keys(ch)
            time.sleep(random.uniform(0.05, 0.12))
        time.sleep(random.uniform(2.5, 3.5))  # let autocomplete settle
        _dump(driver, "dump_location_dropdown.html")
        print("[diagnose] Saved dump_location_dropdown.html")

        # Close dropdown
        loc_inp.send_keys(Keys.ESCAPE)
        time.sleep(1)

        # === DUMP 3: Post-search result rows + pagination ===
        # Apply job titles + location ("Jeddah, Makkah al Mukarramah, Saudi Arabia")
        print("[diagnose] Applying job title filters and running Search...")
        _apply_job_titles(driver, inspector)
        _dismiss_open_dropdown(driver)
        time.sleep(random.uniform(2, 4))
        print("[diagnose] Applying location filter (Jeddah, Makkah al Mukarramah, Saudi Arabia)...")
        _apply_location(driver, inspector)
        # ESCAPE clears the just-selected chip in snov's location typeahead — skip it here.
        _dismiss_open_dropdown(driver, escape=False)
        time.sleep(random.uniform(2, 4))
        _click_search(driver, inspector)
        time.sleep(random.uniform(5, 8))
        _dump(driver, "dump_after_search.html")
        print("[diagnose] Saved dump_after_search.html")

        # === DUMP 4: Find email modal (open it on the first row) ===
        print("[diagnose] Clicking first 'Find email' button to open modal...")
        find_btns = driver.find_elements(
            By.XPATH,
            "//table//tr[contains(@class,'row')]//button[.//span[normalize-space(text())='Find email']]",
        )
        if not find_btns:
            print("[diagnose] No 'Find email' buttons found — skipping modal dump")
        else:
            btn = find_btns[0]
            try:
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
                try:
                    btn.click()
                except Exception:
                    driver.execute_script("arguments[0].click();", btn)
                time.sleep(random.uniform(3, 5))  # let the modal fully render
                _dump(driver, "dump_find_email_modal.html")
                print("[diagnose] Saved dump_find_email_modal.html")
            except Exception as e:
                print(f"[diagnose] Could not open Find email modal: {e}")

        print("\n[diagnose] All dumps saved. Keep the browser open so you can inspect the modal.")
        print("[diagnose] Press Enter here to close the browser and exit.")
        input()
    finally:
        try:
            driver.quit()
        except Exception:
            pass


if __name__ == "__main__":
    main()
