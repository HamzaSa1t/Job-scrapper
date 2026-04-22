"""Orchestrator for the snov.io prospect scraper.

Flow:
  1. Launch visible Chrome (so user can log in manually).
  2. Open the prospect database search URL.
  3. Wait for user to confirm login via Enter in terminal.
  4. Inspect DOM to discover selectors.
  5. Apply filters (company size, location, job titles).
  6. Paginate through all result pages, extracting rows.
  7. Export to snov_prospects.xlsx and print summary.
"""
from __future__ import annotations

import argparse
import os
import random
import time

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    StaleElementReferenceException,
)
from selenium.webdriver.common.by import By

from snov_client import build_driver, check_and_handle_captcha
from snov_exporter import load_existing_records, write_snov_xlsx
from snov_filters import apply_all_filters
from snov_parser import (
    SnovInspector,
    credits_exhausted,
    dismiss_modal,
    dump_html,
    extract_row,
    reveal_email_in_row,
    reveal_linkedin_for_row,
)

TARGET_URL = "https://app.snov.io/database-search/prospects"
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "snov_prospects.xlsx")


def run(dump_only: bool = False) -> None:
    email_target = _prompt_email_target()

    # Load any prior run's records so this run appends instead of overwrites.
    existing = load_existing_records(OUTPUT_PATH)
    if existing:
        with_email = sum(1 for r in existing if r.get("employee_email"))
        print(f"[scraper] Loaded {len(existing)} existing records ({with_email} with email) — new prospects will be appended.")

    driver = build_driver()
    # Pre-allocate with existing data so partial results are preserved even
    # if scraping raises mid-loop.
    records: list[dict] = list(existing)
    try:
        print(f"[scraper] Opening {TARGET_URL}")
        driver.get(TARGET_URL)

        # Let the page settle, then branch on whether snov redirected us to
        # the login screen or dropped us straight onto the prospect search.
        time.sleep(random.uniform(3, 5))
        if "/login" in driver.current_url.lower():
            print("[scraper] Login page detected — log in via the browser, then press Enter here to continue...")
            input()
            time.sleep(random.uniform(3, 5))
        else:
            print("[scraper] Already logged in — continuing.")

        check_and_handle_captcha(driver)

        if dump_only:
            dump_html(driver, os.path.join(os.path.dirname(OUTPUT_PATH), "dom_dump.html"))
            return

        inspector = SnovInspector()
        inspector.inspect_filters(driver)

        apply_all_filters(driver, inspector)
        check_and_handle_captcha(driver)
        time.sleep(random.uniform(3, 6))

        inspector.inspect_results(driver)

        try:
            paginate_and_scrape(driver, inspector, all_records=records, email_target=email_target)
        except Exception as e:
            print(f"[scraper] scrape raised mid-loop: {e!r} — saving partial results")

    finally:
        if records:
            try:
                write_snov_xlsx(records, OUTPUT_PATH)
            except Exception as e:
                print(f"[scraper] write_snov_xlsx failed: {e!r}")
        print_summary(records)
        # Keep the Python process alive so chromedriver doesn't terminate
        # Chrome on script exit. Block here until the user is done.
        try:
            input("\n[scraper] Browser is staying open. Press Enter here to close it and exit...")
        except Exception:
            pass


def paginate_and_scrape(
    driver,
    inspector,
    all_records: list[dict] | None = None,
    email_target: int | None = None,
) -> list[dict]:
    """Scrape pages until `email_target` emails are collected, or all pages are exhausted.

    `email_target` counts records whose `employee_email` is non-empty (whether
    visible on the page or revealed via Find email). None means no limit.

    The caller can pass in a pre-allocated `all_records` list so partial results
    survive even if this function raises mid-loop.
    """
    if all_records is None:
        all_records = []
    # Seed dedup set from preloaded records so prospects from prior runs
    # aren't re-added on this pass.
    seen: set[tuple] = {
        (r.get("employee_name") or "", r.get("company_name") or "")
        for r in all_records
    }
    page = 1
    max_pages = 200
    credits_out = False
    # Counts only NEW emails added this run — preloaded ones don't count
    # toward the user's target, otherwise rerunning with target=10 could
    # exit immediately when the file already has 10+ emails.
    emails_collected = 0

    while page <= max_pages:
        check_and_handle_captcha(driver)

        strategy, value = inspector.sel["prospect_row"]
        by = By.CSS_SELECTOR if strategy == "css" else By.XPATH

        new_on_page = 0
        idx = 0
        max_rows_seen = 0
        while True:
            # Re-fetch rows at the top of every iteration. The LinkedIn reveal
            # navigates to the detail page and back, which invalidates every
            # row reference we held. Re-querying keeps index-based iteration
            # stable since snov doesn't reorder results between our visits,
            # and picks up any rows that lazy-loaded during navigation.
            #
            # If we appear to be past the last row, poll briefly before
            # concluding end-of-page: after a back-navigation the results
            # list can re-paint in stages, and a premature find_elements
            # call may return fewer rows than really exist. We confirm by
            # waiting for the count to meet or exceed the highest we've
            # seen this page, or to stabilise across two consecutive polls.
            rows = driver.find_elements(by, value)
            if idx >= len(rows):
                deadline = time.time() + 5
                prev_len = -1
                while time.time() < deadline:
                    if len(rows) >= max_rows_seen and len(rows) == prev_len:
                        break
                    prev_len = len(rows)
                    time.sleep(0.4)
                    rows = driver.find_elements(by, value)
            if len(rows) > max_rows_seen:
                max_rows_seen = len(rows)
            if idx >= len(rows):
                break
            row = rows[idx]

            try:
                rec = extract_row(row)
            except StaleElementReferenceException:
                idx += 1
                continue
            except Exception as e:
                print(f"[scrape]   row {idx} extract failed: {e!r}")
                idx += 1
                continue

            # Skip empty / header rows
            if not rec.get("employee_name"):
                idx += 1
                continue

            key = (rec.get("employee_name") or "", rec.get("company_name") or "")
            if key in seen:
                print(f"[scrape]   skip (dedup) '{rec.get('employee_name')}' @ '{rec.get('company_name')}'")
                idx += 1
                continue
            seen.add(key)

            # Skip rows where snov shows "Saved" — this prospect was already
            # collected in a prior session. Drop entirely (don't add, don't
            # count). Match either a button-with-span or a bare element with
            # text "Saved" since snov's markup varies.
            saved_xpaths = [
                ".//button[.//span[normalize-space(text())='Saved']]",
                ".//button[normalize-space(text())='Saved']",
                ".//span[normalize-space(text())='Saved' and not(ancestor::button)]",
            ]
            is_saved = False
            for xp in saved_xpaths:
                try:
                    if row.find_elements(By.XPATH, xp):
                        is_saved = True
                        break
                except Exception:
                    continue
            if is_saved:
                print(f"[scrape]   skip (saved) '{rec.get('employee_name')}' @ '{rec.get('company_name')}'")
                idx += 1
                continue

            # Reveal email via snov.io's "Find email" button (uses a credit).
            # Wrap in try/except — if this raises, we still keep the record
            # (without the email) so the loop and final export survive.
            target_reached = email_target is not None and emails_collected >= email_target
            if not rec.get("employee_email") and not credits_out and not target_reached:
                try:
                    revealed = reveal_email_in_row(driver, row, list_name="Prospect list")
                    if revealed:
                        rec["employee_email"] = revealed
                        print(f"[scrape]   revealed email for {rec.get('employee_name')}: {revealed}")
                    else:
                        if credits_exhausted(driver):
                            credits_out = True
                            dismiss_modal(driver)
                            print("[scrape] credits exhausted — stopping email reveals")
                        else:
                            print(f"[scrape]   reveal attempt for {rec.get('employee_name')} returned no email")
                except Exception as e:
                    print(f"[scrape]   reveal raised for {rec.get('employee_name')}: {e!r}")
                finally:
                    # Always close any leftover popup/modal so the next row's
                    # Find email click isn't blocked by a stale overlay.
                    try:
                        dismiss_modal(driver)
                    except Exception:
                        pass
                time.sleep(random.uniform(1.0, 2.2))

            # Reveal LinkedIn URL by opening the prospect detail page in a
            # new tab. The search tab is left untouched, so filter state
            # and row refs stay valid. Skipped once the email target is
            # reached to avoid the extra tab churn on a record we'd drop.
            if not rec.get("linkedin_url") and not target_reached:
                try:
                    linkedin = reveal_linkedin_for_row(driver, row)
                    if linkedin:
                        rec["linkedin_url"] = linkedin
                        print(f"[scrape]   got LinkedIn for {rec.get('employee_name')}: {linkedin}")
                    else:
                        print(f"[scrape]   no LinkedIn found for {rec.get('employee_name')}")
                except Exception as e:
                    print(f"[scrape]   linkedin reveal raised for {rec.get('employee_name')}: {e!r}")
                time.sleep(random.uniform(1.5, 3.0))

            all_records.append(rec)
            new_on_page += 1
            if rec.get("employee_email"):
                emails_collected += 1

            print(
                f"[scrape]   + ADDED '{rec.get('employee_name')}' @ '{rec.get('company_name')}' "
                f"(email: {rec.get('employee_email') or '—'}, linkedin: {rec.get('linkedin_url') or '—'})"
            )

            if email_target is not None and emails_collected >= email_target:
                print(f"[scrape] email target reached ({emails_collected}/{email_target}) — stopping")
                return all_records

            idx += 1

        print(f"[scrape] page {page}: {max_rows_seen} rows visible, {new_on_page} new, {len(all_records)} total, {emails_collected} with email")

        try:
            has_next = _go_to_next_page(driver, inspector)
        except Exception as e:
            print(f"[scrape] next-page check failed: {e!r}")
            has_next = False
        if not has_next:
            print("[scrape] no next page — done")
            break

        page += 1
        time.sleep(random.uniform(3, 6))

    return all_records


def _go_to_next_page(driver, inspector) -> bool:
    if "next_button" not in inspector.sel:
        return False

    strategy, value = inspector.sel["next_button"]
    by = By.CSS_SELECTOR if strategy == "css" else By.XPATH
    try:
        btns = driver.find_elements(by, value)
    except Exception:
        return False

    for btn in btns:
        try:
            if not btn.is_displayed():
                continue
            if not btn.is_enabled():
                continue
            aria_disabled = (btn.get_attribute("aria-disabled") or "").lower()
            if aria_disabled == "true":
                continue
            cls = (btn.get_attribute("class") or "").lower()
            if "disabled" in cls:
                continue
        except StaleElementReferenceException:
            continue

        try:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
            time.sleep(random.uniform(0.5, 1.0))
            btn.click()
            return True
        except ElementClickInterceptedException:
            try:
                driver.execute_script("arguments[0].click();", btn)
                return True
            except Exception:
                continue
        except Exception:
            continue

    return False


def _prompt_email_target() -> int | None:
    """Ask the user how many emails to collect before stopping. Empty/invalid = no limit."""
    raw = input("[scraper] How many emails do you want to collect? (Enter for no limit): ").strip()
    if not raw:
        return None
    try:
        n = int(raw)
    except ValueError:
        print(f"[scraper] '{raw}' is not a number — running with no limit.")
        return None
    if n <= 0:
        return None
    print(f"[scraper] Will stop after collecting {n} emails.")
    return n


def print_summary(records: list[dict]) -> None:
    total = len(records)
    with_email = sum(1 for r in records if r.get("employee_email"))
    linkedin_only = sum(1 for r in records if not r.get("employee_email") and r.get("linkedin_url"))
    neither = total - with_email - linkedin_only

    print("\n=== Snov.io Scrape Complete ===")
    print(f"Total scraped:   {total}")
    print(f"With email:      {with_email}")
    print(f"LinkedIn only:   {linkedin_only}")
    print(f"Neither:         {neither}")
    if total:
        print(f"Output: {OUTPUT_PATH}")
    else:
        print("No records scraped — no Excel file written.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-html", action="store_true", help="Save rendered DOM to dom_dump.html and exit")
    args = parser.parse_args()
    run(dump_only=args.dump_html)


if __name__ == "__main__":
    main()
