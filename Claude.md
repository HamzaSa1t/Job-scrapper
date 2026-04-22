# Snov.io Prospect Scraper

Build a Python web scraper for snov.io that extracts prospect data from the database search page.

## Target URL

```
https://app.snov.io/database-search/prospects
```

> This page requires login. Use Selenium with a real Chrome browser (not headless) 
> so the user can log in manually before the scraper starts.
> After login, the scraper takes over automatically.

## Technical Requirements

- Use `Selenium` with Chrome (visible, not headless) for login
- After user confirms login in terminal, switch to automated scraping
- **Before doing anything else**, open the target URL and inspect the DOM to identify the correct CSS selectors and HTML structure for filters, results, and pagination — do not hardcode selectors without checking first
- Add random delays between actions (3–6 seconds) to avoid detection
- Rotate user-agent headers where possible
- Handle pagination automatically — go through all result pages
- If a CAPTCHA appears, pause and prompt the user in terminal to solve it, then continue

## Filters to Apply

Apply these filters on the search page before scraping:

**Company Size:**
- 501–1,000
- 1,001–5,000
- 5,001–10,000
- 10,001+

**Location:**
- Jeddah, Makkah al Mukarramah, Saudi Arabia

**Job Titles** (add each as a separate entry):
- `Software Engineer`
- Any title containing `Software Engineer`
- Any title containing `AI`
- Any title containing `Artificial Intelligence`
- Any title containing `ML`
- Any title containing `Machine Learning`
- Any title containing `Data Scientist`
- Any title containing `Web Developer`

## Fields to Extract

Leave as `null` if not found:

| Field | Description |
|---|---|
| `employee_name` | Full name of the prospect |
| `company_name` | Company they work at |
| `employee_email` | Work email address |
| `linkedin_url` | LinkedIn profile URL |

## Output

Export one Excel file:
- `snov_prospects.xlsx`

Color-code the rows:
- 🟢 Green → email found
- 🟡 Yellow → no email but LinkedIn available
- 🔴 Red → neither email nor LinkedIn found

Print a terminal summary when done:
- Total prospects scraped
- Prospects with email
- Prospects with LinkedIn only
- Prospects with neither

---

> Today's date: **April 20, 2025**

