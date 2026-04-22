"""Runtime DOM inspection and per-row data extraction for snov.io prospect pages."""
from __future__ import annotations

import re
import time
from typing import Optional

from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
from selenium.webdriver.common.by import By


class SelectorDiscoveryError(Exception):
    pass


# Priority-ordered candidate selectors for each logical DOM target.
# The inspector tries these in order and caches the first one that hits.
CANDIDATES = {
    # Real snov.io selectors (confirmed from DOM dump)
    "job_title_input": [
        ("css", "input[placeholder='Enter one or more job titles']"),
    ],
    "location_input": [
        ("css", "input[placeholder=\"Select prospect's location\"]"),
    ],
    "company_size_input": [
        ("css", "input[placeholder='Choose number of employees']"),
    ],
    "search_button": [
        ("xpath", "//div[contains(@class,'db-search__footer')]//button[.//span[normalize-space(text())='Search']]"),
        ("css", "div.db-search__footer button.snv-btn"),
        ("xpath", "//button[normalize-space(.)='Search' and not(contains(@class,'disabled')) and not(ancestor::*[contains(@class,'modal')])]"),
    ],
    # Dropdown that opens when an input is clicked
    "autocomplete_dropdown": [
        ("css", "ul.snov-filter__block-input-items"),
        ("css", "div.snov-filter__autocomplete"),
        ("css", "[class*='autocomplete']"),
        ("css", "[class*='dropdown']"),
        ("css", "[role='listbox']"),
    ],
    # Result rows — snov uses proprietary class names; after search we'll look for these patterns
    "prospect_row": [
        ("css", "div.db-search__result--prospects tr"),
        ("css", "div.db-search__result tr"),
        ("css", "tr[class*='prospect']"),
        ("css", "div[class*='prospect-item']"),
        ("css", "div[class*='prospectsListItem']"),
        ("css", ".db-search__result tbody tr"),
        ("css", ".db-search__result table tr"),
        ("css", "div[class*='search-result'] tr"),
        ("css", "div[class*='search-result'] div[class*='row']"),
    ],
    "results_container": [
        ("css", "div.db-search__result--prospects"),
        ("css", "div.db-search__result"),
    ],
    "next_button": [
        ("css", "button[aria-label='Next']"),
        ("css", "button[aria-label='Next page']"),
        ("css", "a[aria-label='Next']"),
        ("css", "button[class*='pagination-next']"),
        ("xpath", "//button[normalize-space(.)='Next']"),
        ("xpath", "//button[.//*[local-name()='svg' and contains(@class,'next')]]"),
        ("xpath", "//li[contains(@class,'next')]//button"),
        ("xpath", "//li[contains(@class,'next')]//a"),
        ("xpath", "//nav[contains(@class,'pagination')]//button[last()]"),
    ],
    "loading_spinner": [
        ("css", "div[class*='spinner']"),
        ("css", "div[class*='loader']"),
        ("css", "div[class*='loading']"),
    ],
}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


# Targets that only exist AFTER filters are applied and Search button is clicked.
POST_FILTER_TARGETS = {"prospect_row", "next_button"}


class SnovInspector:
    def __init__(self):
        self.sel: dict[str, tuple[str, str]] = {}

    def inspect_filters(self, driver) -> None:
        """First pass — detect filter controls (run before applying filters)."""
        print("\n[inspector] Scanning DOM for filter selectors...")
        self._scan(driver, {k: v for k, v in CANDIDATES.items() if k not in POST_FILTER_TARGETS})

        # data-testid diagnostic scan
        testids = driver.find_elements(By.CSS_SELECTOR, "[data-testid]")
        unique_ids = sorted({e.get_attribute("data-testid") for e in testids[:80] if e.get_attribute("data-testid")})
        if unique_ids:
            print(f"[inspector] data-testid anchors detected: {unique_ids[:20]}")

    def inspect_results(self, driver) -> None:
        """Second pass — detect result rows + pagination (run after filters applied)."""
        print("\n[inspector] Scanning DOM for result/pagination selectors...")
        self._scan(driver, {k: v for k, v in CANDIDATES.items() if k in POST_FILTER_TARGETS})

        if "prospect_row" not in self.sel:
            raise SelectorDiscoveryError(
                "Could not detect prospect row selector after filters applied. "
                "Run with --dump-html to save the rendered DOM for manual inspection, "
                "then share the dump so selectors can be updated."
            )

        if "next_button" not in self.sel:
            print("[inspector] no pagination button found — likely single-page result "
                  "(free-tier snov.io plans cap results at 20 per search)")

    def _scan(self, driver, targets: dict) -> None:
        for target, candidates in targets.items():
            found = None
            for strategy, value in candidates:
                by = By.CSS_SELECTOR if strategy == "css" else By.XPATH
                try:
                    elems = driver.find_elements(by, value)
                except Exception:
                    continue
                if elems:
                    found = (strategy, value)
                    print(f"[inspector]   {target:22s} -> {strategy}: {value} ({len(elems)} matches)")
                    break
            if found:
                self.sel[target] = found
            else:
                print(f"[inspector]   {target:22s} -> NOT FOUND")

    # Backwards-compat alias
    def inspect_and_cache(self, driver) -> None:
        self.inspect_filters(driver)


def extract_row(row_element) -> dict:
    """Extract 4 fields from a single snov.io prospect row (tr.row).

    Row structure (confirmed from DOM):
      td.row__cell--name > a          -> employee name
      td.row__cell--name > div        -> job title (ignored)
      .row__cell--company-name > a    -> company name
      td.row__cell--email             -> email cell (often empty / "Find email" button)
      a[href*='linkedin.com/in']      -> linkedin URL if visible
    """
    rec = {
        "employee_name": None,
        "company_name": None,
        "employee_email": None,
        "linkedin_url": None,
    }

    # Skip header row (has no td with row__cell--name class)
    try:
        if not row_element.find_elements(By.CSS_SELECTOR, "td.row__cell--name"):
            return rec
    except StaleElementReferenceException:
        return rec

    try:
        rec["employee_name"] = _first_text(row_element, [
            ("css", "td.row__cell--name > a"),
            ("css", "td.row__cell--name a"),
        ])
    except StaleElementReferenceException:
        return rec

    try:
        rec["company_name"] = _first_text(row_element, [
            ("css", ".row__cell--company-name a"),
            ("css", ".row__cell--company-name"),
            ("css", "td.row__cell--company a"),
        ])
    except StaleElementReferenceException:
        pass

    # Email: only take if visibly present (never click Find email — costs credits)
    try:
        email_cell_elems = row_element.find_elements(By.CSS_SELECTOR, "td.row__cell--email")
        for cell in email_cell_elems:
            try:
                # Skip the empty-state placeholder
                if cell.find_elements(By.CSS_SELECTOR, ".row__cell-empty"):
                    continue
                txt = (cell.text or "").strip()
                m = EMAIL_RE.search(txt)
                if m:
                    rec["employee_email"] = m.group(0)
                    break
                href = _first_attr(cell, [("css", "a[href^='mailto:']")], attr="href")
                if href:
                    addr = href.replace("mailto:", "").strip()
                    if EMAIL_RE.fullmatch(addr):
                        rec["employee_email"] = addr
                        break
            except StaleElementReferenceException:
                continue
    except StaleElementReferenceException:
        pass

    try:
        rec["linkedin_url"] = _first_attr(row_element, [
            ("css", "a[href*='linkedin.com/in/']"),
            ("css", "a[href*='linkedin.com/pub/']"),
        ], attr="href")
    except StaleElementReferenceException:
        pass

    return rec


def _first_text(scope, candidates: list[tuple]) -> Optional[str]:
    for strategy, sel in candidates:
        by = By.CSS_SELECTOR if strategy == "css" else By.XPATH
        try:
            elems = scope.find_elements(by, sel)
        except (NoSuchElementException, StaleElementReferenceException):
            continue
        for e in elems:
            try:
                txt = (e.text or "").strip()
            except StaleElementReferenceException:
                continue
            if txt:
                return txt
    return None


def _first_attr(scope, candidates: list[tuple], attr: str) -> Optional[str]:
    for strategy, sel in candidates:
        by = By.CSS_SELECTOR if strategy == "css" else By.XPATH
        try:
            elems = scope.find_elements(by, sel)
        except (NoSuchElementException, StaleElementReferenceException):
            continue
        for e in elems:
            try:
                v = e.get_attribute(attr)
            except StaleElementReferenceException:
                continue
            if v:
                return v.strip()
    return None


def dump_html(driver, path: str = "dom_dump.html") -> None:
    """Debug helper: save rendered DOM to disk for manual inspection."""
    html = driver.execute_script("return document.documentElement.outerHTML")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"[dump] Rendered DOM saved to {path}")


def reveal_email_in_row(
    driver,
    row_element,
    list_name: Optional[str] = None,
    timeout: int = 20,
) -> Optional[str]:
    """Click the row's 'Find email' button, select a list from the popup, and wait.

    snov.io flow (confirmed from DOM):
      1. Click `<button><span>Find email</span></button>` in the row's action cell.
      2. A `.pl-select__dropdown` with `ul.pl-select__list` opens.
      3. Click a `li.pl-select__item` whose `span.pl-select__item-name` matches `list_name`.
         If `list_name` is None, click the first available list item.
      4. Wait for the row's `td.row__cell--email` to populate.

    Returns the discovered email or None. Never raises.
    """
    # Step 1: click Find email
    try:
        btns = row_element.find_elements(
            By.XPATH,
            ".//button[.//span[normalize-space(text())='Find email']]",
        )
    except Exception:
        return None

    if not btns:
        return None

    btn = btns[0]
    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
        try:
            btn.click()
        except Exception:
            driver.execute_script("arguments[0].click();", btn)
    except Exception:
        return None

    # Step 2 + 3: wait for pl-select dropdown, then click the target list item
    if not _select_list_in_popup(driver, list_name, timeout=6):
        # Couldn't click a list — nothing else to do
        return None

    # Step 4: wait for email to populate in the row
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            cells = row_element.find_elements(By.CSS_SELECTOR, "td.row__cell--email")
            for cell in cells:
                try:
                    if cell.find_elements(By.CSS_SELECTOR, ".row__cell-empty"):
                        continue
                    links = cell.find_elements(By.CSS_SELECTOR, "a[href^='mailto:']")
                    for a in links:
                        href = a.get_attribute("href") or ""
                        addr = href.replace("mailto:", "").strip()
                        if EMAIL_RE.fullmatch(addr):
                            return addr
                    txt = (cell.text or "").strip()
                    m = EMAIL_RE.search(txt)
                    if m:
                        return m.group(0)
                except StaleElementReferenceException:
                    continue
        except (StaleElementReferenceException, Exception):
            pass
        time.sleep(0.4)

    return None


def reveal_linkedin_for_row(driver, row_element, timeout: int = 15) -> Optional[str]:
    """Click the prospect's name to open the detail page in a new tab,
    read the LinkedIn URL from the 'in' logo, close the tab, and return
    focus to the search tab.

    snov's name anchor has `target="_blank"`, so a plain click opens it
    in a new tab. That's preferable to `window.open()` via execute_script
    (which Chrome's popup blocker may silently drop) and to driver.back()
    (which discards snov's Vue-stored filter state).

    Returns the LinkedIn URL or None. Never raises.
    """
    try:
        anchors = row_element.find_elements(By.CSS_SELECTOR, "td.row__cell--name > a")
        if not anchors:
            anchors = row_element.find_elements(By.CSS_SELECTOR, "td.row__cell--name a")
    except Exception:
        anchors = []

    if not anchors:
        return None

    original_handle = driver.current_window_handle
    existing_handles = set(driver.window_handles)
    anchor = anchors[0]

    # Click the name — target="_blank" makes this open in a new tab.
    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", anchor)
        try:
            anchor.click()
        except Exception:
            driver.execute_script("arguments[0].click();", anchor)
    except Exception:
        return None

    # Wait for the new tab to appear in the window list.
    new_handle = None
    deadline = time.time() + timeout
    while time.time() < deadline:
        diff = set(driver.window_handles) - existing_handles
        if diff:
            new_handle = next(iter(diff))
            break
        time.sleep(0.2)

    if not new_handle:
        return None

    linkedin_url = None
    try:
        driver.switch_to.window(new_handle)

        # Wait for the detail-page URL to settle. A freshly-opened tab can
        # briefly read as about:blank before the navigation kicks in, so
        # poll rather than check once.
        landed = False
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                cur = driver.current_url or ""
            except Exception:
                cur = ""
            if "/prospects/view/" in cur:
                landed = True
                break
            time.sleep(0.3)

        if landed:
            deadline = time.time() + timeout
            while time.time() < deadline:
                try:
                    linkedin_url = _find_prospect_linkedin(driver)
                    if linkedin_url:
                        break
                except Exception:
                    pass
                time.sleep(0.4)
    finally:
        # Always close the scratch tab and return focus to the search tab,
        # even if something raised above.
        try:
            driver.close()
        except Exception:
            pass
        try:
            driver.switch_to.window(original_handle)
        except Exception:
            pass

    return linkedin_url


def _find_prospect_linkedin(driver) -> Optional[str]:
    """Find the prospect's LinkedIn URL on a snov.io prospect detail page.

    snov marks the prospect's LinkedIn anchor with `data-type="LINKEDIN_PROFILE"`
    inside a `div.social-links` panel — a semantic, purpose-specific hook that
    won't collide with nav links (snov's own nav uses /linkedin/... routes, not
    linkedin.com URLs). The .social-links fallbacks guard against a future
    rename of the data-type attribute.
    """
    selectors = [
        "a[data-type='LINKEDIN_PROFILE']",
        "div.social-links a[href*='linkedin.com/in/']",
        "div.social-links a[href*='linkedin.com']",
    ]
    for sel in selectors:
        try:
            anchors = driver.find_elements(By.CSS_SELECTOR, sel)
        except Exception:
            continue
        for a in anchors:
            try:
                href = (a.get_attribute("href") or "").strip()
            except StaleElementReferenceException:
                continue
            if href and "linkedin.com" in href:
                return href
    return None


def _select_list_in_popup(driver, list_name: Optional[str], timeout: int = 6) -> bool:
    """Select a list in the open pl-select popup (triggered by Find email)."""
    # First wait for the open dropdown to appear
    deadline = time.time() + timeout
    items = []
    while time.time() < deadline:
        try:
            # Only match the currently-open one
            items = driver.find_elements(
                By.CSS_SELECTOR,
                "div.pl-select--opened ul.pl-select__list li.pl-select__item, "
                "div.v-popper--shown ul.pl-select__list li.pl-select__item",
            )
            if items:
                break
        except Exception:
            pass
        time.sleep(0.2)

    # Fallback: any visible pl-select__item
    if not items:
        try:
            items = driver.find_elements(By.CSS_SELECTOR, "ul.pl-select__list li.pl-select__item")
            items = [i for i in items if _is_visible(i)]
        except Exception:
            items = []

    if not items:
        return False

    # Pick by name if provided, else first
    target = None
    if list_name:
        for it in items:
            try:
                name_el = it.find_elements(By.CSS_SELECTOR, "span.pl-select__item-name")
                text = name_el[0].text.strip() if name_el else it.text.strip()
                if list_name.lower() in text.lower():
                    target = it
                    break
            except StaleElementReferenceException:
                continue
    if target is None:
        target = items[0]

    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", target)
        try:
            target.click()
        except Exception:
            driver.execute_script("arguments[0].click();", target)
        return True
    except Exception:
        return False


def _is_visible(el) -> bool:
    try:
        return el.is_displayed()
    except Exception:
        return False


def credits_exhausted(driver) -> bool:
    """Detect if a 'no credits' / upgrade-plan modal is blocking further reveals."""
    xpaths = [
        "//div[contains(@class,'modal') and .//*[contains(translate(., 'UPGRADE', 'upgrade'),'upgrade')]]",
        "//div[contains(@class,'modal')]//*[contains(., 'credit') or contains(., 'Credit') or contains(., 'CREDIT')]",
        "//div[contains(@class,'modal')]//*[contains(., 'limit') or contains(., 'Limit')]",
        "//div[contains(@class,'upgrade-plan') and not(contains(@class,'db-search__list-upgrade-plan'))]",
    ]
    for xp in xpaths:
        try:
            if driver.find_elements(By.XPATH, xp):
                return True
        except Exception:
            continue
    return False


def dismiss_modal(driver) -> None:
    """Try to close any open modal by clicking Cancel / close icon / pressing Escape."""
    from selenium.webdriver.common.keys import Keys
    close_candidates = [
        "//div[contains(@class,'modal')]//button[normalize-space(.)='Cancel']",
        "//div[contains(@class,'modal')]//button[normalize-space(.)='Close']",
        "//div[contains(@class,'modal')]//button[contains(@class,'close')]",
        "//div[contains(@class,'modal')]//*[contains(@class,'close-icon')]",
    ]
    for xp in close_candidates:
        try:
            btns = driver.find_elements(By.XPATH, xp)
            for b in btns:
                try:
                    b.click()
                    time.sleep(0.5)
                    return
                except Exception:
                    continue
        except Exception:
            continue
    try:
        driver.switch_to.active_element.send_keys(Keys.ESCAPE)
    except Exception:
        pass
