# src/pipeline.py
from pathlib import Path
import time
import numpy as np
import pandas as pd
import requests

if __package__:
    from .config import get_database_path, get_sec_headers
else:
    from config import get_database_path, get_sec_headers

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_COMPANIES_CSV = PROJECT_ROOT / "data" / "companies.csv"

COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

XBRL_TAG_GROUPS = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireproductiveAssets",
    ],
    "rnd_expense": [
        "ResearchAndDevelopmentExpense",
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
    ],
    "net_income": [
        "NetIncomeLoss",
        "ProfitLoss",
    ],
}


def normalize_cik(cik_value) -> str | None:
    """Return a zero-padded 10-digit CIK string or None if invalid."""
    if pd.isna(cik_value):
        return None
    digits = "".join(ch for ch in str(cik_value) if ch.isdigit())
    if not digits:
        return None
    return digits.zfill(10)


def load_companies_csv(csv_path: str | Path = DEFAULT_COMPANIES_CSV) -> pd.DataFrame:
    """Load and clean the company universe CSV from data/companies.csv."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Companies CSV not found at: {path}")

    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]

    required = {"cik", "company_name"}
    if not required.issubset(df.columns):
        raise ValueError(f"CSV must contain columns: {required}")

    df["cik"] = df["cik"].apply(normalize_cik)
    df = df.dropna(subset=["cik", "company_name"]).copy()
    df["ticker"] = df.get("ticker", pd.Series(dtype=str)).astype(str).str.strip().str.upper()
    df.loc[df["ticker"].isin(["", "NAN", "NONE"]), "ticker"] = None
    df["sector"] = df.get("sector", "Unknown").fillna("Unknown").astype(str).str.strip()
    df["fiscal_year_end"] = df.get("fiscal_year_end", "12-31").fillna("12-31").astype(str).str.strip()
    df = df.drop_duplicates(subset=["cik"], keep="first").reset_index(drop=True)
    return df


def fetch_company_facts(cik: str, sleep_sec: float = 0.2) -> dict | None:
    """Fetch SEC companyfacts JSON with basic error handling and rate limiting."""
    url = COMPANY_FACTS_URL.format(cik=cik)
    try:
        time.sleep(sleep_sec)
        resp = requests.get(url, headers=get_sec_headers(), timeout=20)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 403:
            raise
        print(f"[WARN] Failed to fetch CIK {cik}: {exc}")
        return None
    except requests.RequestException as exc:
        print(f"[WARN] Failed to fetch CIK {cik}: {exc}")
        return None


def extract_metric_rows(facts_json: dict, metric_name: str, tags: list[str]) -> pd.DataFrame:
    """Extract quarterly/YTD USD observations for a metric from XBRL companyfacts."""
    us_gaap = facts_json.get("facts", {}).get("us-gaap", {})
    records = []

    for tag in tags:
        tag_obj = us_gaap.get(tag)
        if not tag_obj:
            continue
        units = tag_obj.get("units", {}).get("USD", [])
        for item in units:
            form = item.get("form", "")
            if form not in {"10-Q", "10-K", "10-Q/A", "10-K/A"}:
                continue
            end_str = item.get("end")
            val = item.get("val")
            if end_str is None or val is None:
                continue

            start_dt = pd.to_datetime(item.get("start"), errors="coerce")
            end_dt = pd.to_datetime(end_str, errors="coerce")
            filed_dt = pd.to_datetime(item.get("filed"), errors="coerce")
            if pd.isna(end_dt):
                continue

            duration_days = (end_dt - start_dt).days if pd.notna(start_dt) else np.nan

            records.append({
                "metric": metric_name,
                "tag": tag,
                "val": float(val),
                "start_date": start_dt,
                "end_date": end_dt,
                "filed_date": filed_dt,
                "form": form,
                "duration_days": duration_days,
                "fy": item.get("fy"),
                "fp": item.get("fp"),
            })
        if records:
            break

    return pd.DataFrame(records)


def convert_ytd_to_quarterly(df_metric: pd.DataFrame) -> pd.DataFrame:
    """Convert cumulative YTD flow figures into standalone single-quarter figures where possible."""
    if df_metric.empty:
        return pd.DataFrame(columns=["end_date", "filed_date", "form", "cal_year", "cal_quarter", "adjusted_val"])

    df = df_metric.copy()
    df = df.sort_values(["end_date", "start_date", "filed_date"]).drop_duplicates(
        subset=["end_date", "start_date", "form"], keep="last"
    )

    df["is_cumulative"] = df["duration_days"].notna() & (df["duration_days"] > 115)
    df["cal_year"] = df["end_date"].dt.year
    df["cal_quarter"] = df["end_date"].dt.quarter

    df = df.sort_values(["cal_year", "end_date", "filed_date"]).copy()
    df["adjusted_val"] = df["val"]

    for _, grp in df.groupby("cal_year", sort=True):
        cum_rows = grp[grp["is_cumulative"]]
        if len(cum_rows) > 1:
            diffs = cum_rows["val"].diff().fillna(cum_rows["val"])
            diffs = diffs.where(diffs >= 0, cum_rows["val"])
            df.loc[cum_rows.index, "adjusted_val"] = diffs

    df["priority"] = np.where(df["is_cumulative"], 1, 0)
    df = df.sort_values(["end_date", "priority", "filed_date"])
    best = df.groupby("end_date", as_index=False).last()
    return best[["end_date", "filed_date", "form", "cal_year", "cal_quarter", "adjusted_val"]]


def process_single_company(cik: str, facts_json: dict) -> pd.DataFrame:
    """Combine extracted metrics for one company into a clean quarterly DataFrame."""
    merged = None

    for metric, tags in XBRL_TAG_GROUPS.items():
        raw_m = extract_metric_rows(facts_json, metric, tags)
        if raw_m.empty:
            continue
        clean_m = convert_ytd_to_quarterly(raw_m).rename(columns={"adjusted_val": metric})
        if merged is None:
            merged = clean_m
        else:
            merged = pd.merge(
                merged,
                clean_m[["end_date", metric]],
                on="end_date",
                how="outer",
            )

    if merged is None or merged.empty:
        return pd.DataFrame()

    merged["end_date"] = pd.to_datetime(merged["end_date"])
    merged = merged.sort_values("end_date").reset_index(drop=True)
    merged["calendar_year"] = merged["end_date"].dt.year
    merged["calendar_quarter"] = merged["end_date"].dt.quarter

    merged = (
        merged.sort_values(["calendar_year", "calendar_quarter", "end_date", "filed_date"])
        .groupby(["calendar_year", "calendar_quarter"], as_index=False)
        .last()
    )

    merged["fiscal_year"] = merged["calendar_year"]
    merged["fiscal_quarter"] = merged["calendar_quarter"]

    for col in ["revenue", "capex", "rnd_expense", "net_income"]:
        if col not in merged.columns:
            merged[col] = np.nan
        merged[col] = pd.to_numeric(merged[col], errors="coerce")

    merged.loc[merged["revenue"] <= 0, "revenue"] = np.nan

    capex_clean = merged["capex"].clip(lower=0)
    rnd_clean = merged["rnd_expense"].clip(lower=0)
    both_missing = capex_clean.isna() & rnd_clean.isna()
    merged["ai_spend_proxy"] = np.where(
        both_missing,
        np.nan,
        capex_clean.fillna(0.0) + rnd_clean.fillna(0.0),
    )

    merged["ai_spend_share"] = merged["ai_spend_proxy"] / merged["revenue"]
    merged.loc[merged["ai_spend_share"] > 5.0, "ai_spend_share"] = np.nan

    merged["yoy_rev_growth"] = merged["revenue"].pct_change(periods=4, fill_method=None)
    merged["yoy_rev_growth"] = merged["yoy_rev_growth"].clip(lower=-0.95, upper=5.0)

    future_rev = merged["revenue"].shift(-4)
    merged["fwd_4q_rev_growth"] = (future_rev - merged["revenue"]) / merged["revenue"]
    merged["fwd_4q_rev_growth"] = merged["fwd_4q_rev_growth"].clip(lower=-0.95, upper=5.0)

    merged["is_restated"] = merged["form"].astype(str).str.contains("/A", na=False)
    return merged


def upsert_companies_and_financials(
    conn,
    companies_df: pd.DataFrame,
    min_quarters: int = 8,
    start_year: int = 2022,
    end_year: int = 2026,
) -> int:
    """Insert companies and cleaned quarterly financials into SQLite."""
    inserted_rows = 0

    for _, comp in companies_df.iterrows():
        conn.execute(
            """
            INSERT INTO companies (cik, ticker, company_name, sector, fiscal_year_end)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (cik) DO UPDATE SET
                ticker = COALESCE(excluded.ticker, companies.ticker),
                company_name = excluded.company_name,
                sector = excluded.sector,
                fiscal_year_end = excluded.fiscal_year_end;
            """,
            (comp["cik"], comp["ticker"], comp["company_name"], comp["sector"], comp["fiscal_year_end"]),
        )
        company_id = conn.execute(
            "SELECT company_id FROM companies WHERE cik = ?",
            (comp["cik"],),
        ).fetchone()[0]

        try:
            facts_json = fetch_company_facts(comp["cik"])
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code != 403:
                raise
            print(
                "[WARN] SEC returned HTTP 403; stopping the refresh and "
                "continuing with financial data already in the database."
            )
            break
        if not facts_json:
            continue

        q_df = process_single_company(comp["cik"], facts_json)
        if q_df.empty:
            continue

        q_df = q_df[
            (q_df["calendar_year"] >= start_year) & (q_df["calendar_year"] <= end_year)
        ].copy()

        valid_rev_count = q_df["revenue"].notna().sum()
        if len(q_df) < min_quarters or valid_rev_count < min_quarters:
            continue

        rows_to_insert = []
        for _, r in q_df.iterrows():
            rows_to_insert.append((
                company_id,
                int(r["fiscal_year"]),
                int(r["fiscal_quarter"]),
                int(r["calendar_year"]),
                int(r["calendar_quarter"]),
                r["end_date"].date(),
                r["filed_date"].date() if pd.notna(r["filed_date"]) else None,
                r["form"] if pd.notna(r["form"]) else None,
                None if pd.isna(r["revenue"]) else round(float(r["revenue"]), 2),
                None if pd.isna(r["capex"]) else round(float(r["capex"]), 2),
                None if pd.isna(r["rnd_expense"]) else round(float(r["rnd_expense"]), 2),
                None if pd.isna(r["net_income"]) else round(float(r["net_income"]), 2),
                None if pd.isna(r["ai_spend_proxy"]) else round(float(r["ai_spend_proxy"]), 2),
                None if pd.isna(r["ai_spend_share"]) else round(float(r["ai_spend_share"]), 6),
                None if pd.isna(r["yoy_rev_growth"]) else round(float(r["yoy_rev_growth"]), 6),
                None if pd.isna(r["fwd_4q_rev_growth"]) else round(float(r["fwd_4q_rev_growth"]), 6),
                bool(r["is_restated"]),
            ))

        if rows_to_insert:
            conn.executemany(
                """
                INSERT INTO quarterly_financials (
                    company_id, fiscal_year, fiscal_quarter, calendar_year, calendar_quarter,
                    period_end_date, filed_date, form_type, revenue, capex, rnd_expense,
                    net_income, ai_spend_proxy, ai_spend_share, yoy_rev_growth,
                    fwd_4q_rev_growth, is_restated
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (company_id, calendar_year, calendar_quarter, period_end_date)
                DO UPDATE SET
                    filed_date = excluded.filed_date,
                    form_type = excluded.form_type,
                    revenue = excluded.revenue,
                    capex = excluded.capex,
                    rnd_expense = excluded.rnd_expense,
                    net_income = excluded.net_income,
                    ai_spend_proxy = excluded.ai_spend_proxy,
                    ai_spend_share = excluded.ai_spend_share,
                    yoy_rev_growth = excluded.yoy_rev_growth,
                    fwd_4q_rev_growth = excluded.fwd_4q_rev_growth,
                    is_restated = excluded.is_restated;
                """,
                rows_to_insert,
            )
            inserted_rows += len(rows_to_insert)

    conn.commit()
    return inserted_rows


def seed_fallback_financials(
    conn,
    companies_df: pd.DataFrame,
    start_year: int = 2020,
    quarters: int = 24,
) -> int:
    """Seed chartable demo data from the active fallback company list.

    This is used only for a completely empty local database when SEC financial
    facts are unavailable. Every generated row is marked "DEMO".
    """
    existing = conn.execute(
        "SELECT COUNT(*) FROM quarterly_financials"
    ).fetchone()[0]
    if existing:
        return 0

    rng = np.random.default_rng(439)
    rows_to_insert = []
    company_count = min(len(companies_df), 120)

    for _, comp in companies_df.head(company_count).iterrows():
        conn.execute(
            """
            INSERT INTO companies (cik, ticker, company_name, sector, fiscal_year_end)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (cik) DO UPDATE SET
                ticker = COALESCE(excluded.ticker, companies.ticker),
                company_name = excluded.company_name,
                sector = excluded.sector,
                fiscal_year_end = excluded.fiscal_year_end;
            """,
            (
                comp["cik"],
                comp["ticker"],
                comp["company_name"],
                comp["sector"],
                comp["fiscal_year_end"],
            ),
        )
        company_id = conn.execute(
            "SELECT company_id FROM companies WHERE cik = ?",
            (comp["cik"],),
        ).fetchone()[0]

        base_revenue = rng.uniform(100_000_000, 20_000_000_000)
        spend_share = rng.uniform(0.03, 0.18)

        for quarter_index in range(quarters):
            year = start_year + quarter_index // 4
            quarter = quarter_index % 4 + 1
            period_end_month = quarter * 3
            period_end_day = 31 if period_end_month in (3, 12) else 30
            period_end_date = pd.Timestamp(year=year, month=period_end_month, day=period_end_day).date()
            revenue = base_revenue * (1.02 + rng.normal(0, 0.018)) ** quarter_index
            rnd_expense = revenue * spend_share * rng.uniform(0.45, 0.75)
            capex = revenue * spend_share * rng.uniform(0.25, 0.55)
            ai_spend_proxy = rnd_expense + capex
            ai_spend_share = ai_spend_proxy / revenue
            yoy_growth = rng.normal(0.09, 0.12)
            fwd_growth = 0.055 + 0.18 * ai_spend_share + rng.normal(0, 0.10)

            rows_to_insert.append((
                company_id,
                year,
                quarter,
                year,
                quarter,
                period_end_date,
                period_end_date,
                "DEMO",
                round(revenue, 2),
                round(capex, 2),
                round(rnd_expense, 2),
                round(revenue * rng.normal(0.12, 0.06), 2),
                round(ai_spend_proxy, 2),
                round(ai_spend_share, 6),
                round(yoy_growth, 6),
                round(fwd_growth, 6),
                False,
            ))

    conn.executemany(
        """
        INSERT INTO quarterly_financials (
            company_id, fiscal_year, fiscal_quarter, calendar_year, calendar_quarter,
            period_end_date, filed_date, form_type, revenue, capex, rnd_expense,
            net_income, ai_spend_proxy, ai_spend_share, yoy_rev_growth,
            fwd_4q_rev_growth, is_restated
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        rows_to_insert,
    )
    conn.commit()
    return len(rows_to_insert)


if __name__ == "__main__":
    import sqlite3

    db_path = get_database_path()
    companies = load_companies_csv()
    with sqlite3.connect(db_path) as connection:
        total = upsert_companies_and_financials(connection, companies)
        print(f"Upserted {total} company-quarter records.")
