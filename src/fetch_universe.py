# src/fetch_universe.py
import time
import pandas as pd
import requests

if __package__:
    from .config import get_sec_headers
else:
    from config import get_sec_headers

NASDAQ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nasdaq.com/",
}

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
NASDAQ_100_URL = "https://api.nasdaq.com/api/quote/list-type/nasdaq100"


def fetch_sec_cik_map() -> pd.DataFrame:
    """Download SEC ticker-to-CIK mapping and normalize CIK to 10 digits."""
    resp = requests.get(SEC_TICKERS_URL, headers=get_sec_headers(), timeout=20)
    resp.raise_for_status()
    raw = resp.json()

    rows = []
    for _, item in raw.items():
        ticker = str(item.get("ticker", "")).strip().upper()
        cik_raw = str(item.get("cik_str", "")).strip()
        title = str(item.get("title", "")).strip()
        if ticker and cik_raw.isdigit():
            rows.append({
                "ticker": ticker,
                "cik": cik_raw.zfill(10),
                "sec_company_name": title,
            })

    return pd.DataFrame(rows).drop_duplicates(subset=["ticker"], keep="first")


def fetch_nasdaq_screener(limit: int = 1000) -> pd.DataFrame:
    """Fetch Nasdaq-listed stocks from Nasdaq screener JSON endpoint."""
    url = (
        f"https://api.nasdaq.com/api/screener/stocks"
        f"?tableonly=true&exchange=NASDAQ&limit={limit}&offset=0"
    )
    resp = requests.get(url, headers=NASDAQ_HEADERS, timeout=20)
    resp.raise_for_status()
    payload = resp.json()

    rows = payload.get("data", {}).get("table", {}).get("rows", [])
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    df["symbol"] = df.get("symbol", "").astype(str).str.strip().str.upper()
    df["name"] = df.get("name", "").astype(str).str.strip()
    df["sector"] = df.get("sector", pd.Series("Unknown", index=df.index)).replace("", "Unknown").fillna("Unknown")
    return df[["symbol", "name", "sector"]]


def fetch_nasdaq_100() -> pd.DataFrame:
    """Fetch Nasdaq-100 constituents from Nasdaq list-type endpoint."""
    resp = requests.get(NASDAQ_100_URL, headers=NASDAQ_HEADERS, timeout=20)
    resp.raise_for_status()
    payload = resp.json()

    rows = payload.get("data", {}).get("data", {}).get("rows", [])
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    df["symbol"] = df.get("symbol", "").astype(str).str.strip().str.upper()
    df["companyName"] = df.get("companyName", "").astype(str).str.strip()
    return df[["symbol", "companyName"]].rename(columns={"companyName": "name"})


def build_companies_csv(output_path: str = "data/companies.csv", max_companies: int = 800) -> pd.DataFrame:
    """Combine Nasdaq API data with SEC CIKs and write companies.csv."""
    sec_df = fetch_sec_cik_map()

    nasdaq_df = pd.DataFrame()
    try:
        nasdaq_df = fetch_nasdaq_screener(limit=1200)
    except requests.RequestException as exc:
        print(f"[WARN] Nasdaq screener request failed ({exc}), trying Nasdaq-100 endpoint...")
        try:
            nasdaq_df = fetch_nasdaq_100()
            nasdaq_df["sector"] = "Nasdaq-100"
        except requests.RequestException as exc2:
            print(f"[WARN] Nasdaq-100 request also failed ({exc2}).")

    if nasdaq_df.empty:
        raise RuntimeError(
            "Could not fetch Nasdaq API list. Save a local CSV with columns "
            "'ticker,company_name,sector' and match against sec_df instead."
        )

    merged = pd.merge(nasdaq_df, sec_df, left_on="symbol", right_on="ticker", how="inner")
    merged["company_name"] = merged["name"].where(merged["name"] != "", merged["sec_company_name"])
    merged["fiscal_year_end"] = "12-31"

    merged = (
        merged.drop_duplicates(subset=["cik"], keep="first")
        .head(max_companies)[["cik", "ticker", "company_name", "sector", "fiscal_year_end"]]
        .reset_index(drop=True)
    )

    merged.to_csv(output_path, index=False)
    print(f"Saved {len(merged)} matched companies to {output_path}.")
    return merged


if __name__ == "__main__":
    time.sleep(0.2)
    build_companies_csv()
