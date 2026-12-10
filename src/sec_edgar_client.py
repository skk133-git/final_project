# src/sec_edgar_client.py
import time
import requests

from .config import get_sec_headers

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"


def get_sec_json(url: str, max_retries: int = 3, base_delay: float = 0.2) -> dict | None:
    """GET JSON from data.sec.gov with polite pacing and basic retry on 429/5xx."""
    for attempt in range(max_retries):
        time.sleep(base_delay * (attempt + 1))
        try:
            resp = requests.get(url, headers=get_sec_headers(), timeout=25)
            if resp.status_code == 404:
                return None
            if resp.status_code in {429, 500, 502, 503, 504}:
                continue
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            if attempt == max_retries - 1:
                print(f"[ERROR] Request failed for {url}: {exc}")
                return None
    return None


def fetch_submissions_and_facts(cik_10_digit: str) -> tuple[dict | None, dict | None]:
    """Return (submissions_json, companyfacts_json) for a zero-padded 10-digit CIK."""
    cik = cik_10_digit.strip().zfill(10)
    submissions = get_sec_json(SUBMISSIONS_URL.format(cik=cik))
    facts = get_sec_json(COMPANY_FACTS_URL.format(cik=cik))
    return submissions, facts
