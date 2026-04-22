# Snov.io Prospect Scraper

Selenium-based scraper that pulls prospect records (name, company, email, LinkedIn URL) from [snov.io](https://snov.io)'s Database Search into a color-coded Excel file.

## Features

- Applies configurable filters (job title, location, company size) before scraping.
- Reveals emails for new prospects via snov's "Find email" button.
- Opens each prospect's detail page in a new browser tab to capture their LinkedIn URL (the search results page doesn't show it) — the search tab keeps its filter state.
- Appends to a prior `snov_prospects.xlsx` instead of overwriting; already-scraped prospects are skipped.
- Color codes the Excel output: green = email found, yellow = LinkedIn only, red = neither.
- Stops once a user-specified number of new emails have been collected.
- Saves partial results if interrupted or if the script crashes mid-run.

## Requirements

- Python 3.9+
- Google Chrome installed (the scraper launches a visible Chrome window)
- A snov.io account with remaining "Find email" credits

## Installation

```bash
git clone https://github.com/HamzaSa1t/Job-scrapper.git
cd Job-scrapper
pip install -r requirements.txt
```

## Configuration

Filters live in [`snov_filters.py`](snov_filters.py):

```python
LOCATION_CANDIDATES = ["Jeddah, Makkah al Mukarramah, Saudi Arabia", ...]
JOB_TITLES         = ["Doctor"]         # add more titles here
COMPANY_SIZES      = ["501-1000", "1001-5000", "5001-10000", "10001+"]
```

Edit that file before running to change what the scraper searches for.

## Usage

```bash
python snov_scraper.py
```

What happens step by step:

1. A Chrome window opens on the snov.io database-search page.
2. **If the login page appears**, sign in manually in the browser. On first use the scraper creates a local Chrome profile in `./.chrome_profile/` so subsequent runs stay logged in.
3. Back in the terminal, press **Enter** once you're logged in.
4. The terminal asks: `How many emails do you want to collect?` Enter a number (e.g. `5`) or hit Enter for no limit.
5. The scraper applies the filters, iterates visible rows, reveals emails, and opens each prospect's detail page in a new tab to grab the LinkedIn URL.
6. When the target is reached (or all results are exhausted), results are written to `snov_prospects.xlsx` and a summary is printed.
7. The browser is left open until you press Enter again in the terminal.

### Example run

```
[scraper] How many emails do you want to collect? (Enter for no limit): 5
[scraper] Loaded 7 existing records (7 with email) — new prospects will be appended.
[scraper] Opening https://app.snov.io/database-search/prospects
[scraper] Already logged in — continuing.
[filters] Applying job title filter...
[filters]   added title: 'Doctor'
...
[scrape]   revealed email for Hisham AlTh: h.alth@scfhs.org.sa
[scrape]   got LinkedIn for Hisham AlTh: https://www.linkedin.com/in/hisham-alth-...
[scrape]   + ADDED 'Hisham AlTh' @ 'Saudi Commission for Health Specialties' (email: ..., linkedin: ...)
...
=== Snov.io Scrape Complete ===
Total scraped:   8
With email:      8
LinkedIn only:   0
Neither:         0
Output: snov_prospects.xlsx
```

### Debug mode

Save the rendered search-results DOM to a file without scraping:

```bash
python snov_scraper.py --dump-html
```

## Output

`snov_prospects.xlsx` — four columns:

| Column          | Description                                |
|-----------------|--------------------------------------------|
| `employee_name` | Full name of the prospect                  |
| `company_name`  | Company they work at                       |
| `employee_email`| Work email (revealed by snov; uses credit) |
| `linkedin_url`  | Public LinkedIn profile URL                |

Row colors:

- 🟢 **Green** — email found
- 🟡 **Yellow** — LinkedIn only
- 🔴 **Red** — neither

## Notes & caveats

- **snov.io credits**: Each email reveal costs 1 credit. If credits run out, the scraper stops revealing new emails but continues collecting LinkedIn URLs (free).
- **Free-tier row limit**: Free snov plans cap results at ~20 rows per search with no pagination; the scraper will tell you in the log if no next page is available.
- **First-run login**: You have to log into snov manually in the browser window. The session is cached in `.chrome_profile/` and reused on subsequent runs.
- **"Saved" rows skipped**: Prospects already in one of your snov lists show as "Saved" in the UI; the scraper skips them (they don't count against your target).
- The scraper is rate-limited with randomized delays (3–6s between pages, 1–3s between row actions) to avoid triggering anti-bot detection.

## File layout

```
snov/
├── snov_scraper.py    # Entry point — orchestrates login, filters, scraping, export
├── snov_client.py     # Selenium driver setup + captcha handling
├── snov_filters.py    # Filter definitions (job titles, location, company size)
├── snov_parser.py     # DOM inspection, per-row extraction, email & LinkedIn reveal
├── snov_exporter.py   # Color-coded Excel writer/reader
├── snov_diagnose.py   # Diagnostic helper
├── Claude.md          # Original project spec
├── requirements.txt
└── .gitignore
```

## License

MIT.
