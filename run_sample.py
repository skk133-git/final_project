#!/usr/bin/env python3
"""Run the bundled sample without PostgreSQL or third-party packages."""

import csv
from pathlib import Path
from statistics import mean


SAMPLE_PATH = Path(__file__).resolve().parent / "data" / "sample_quarterly_financials.csv"


def load_sample(path: Path = SAMPLE_PATH) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def numeric_column(rows: list[dict[str, str]], name: str) -> list[float]:
    return [float(row[name]) for row in rows]


def main() -> None:
    rows = load_sample()
    ai_shares = numeric_column(rows, "ai_spend_share")
    forward_growth = numeric_column(rows, "fwd_4q_rev_growth")
    ticker_count = len({row["ticker"] for row in rows})

    print("PostgreSQL-free sample run")
    print(f"Sample file: {SAMPLE_PATH}")
    print(f"Records loaded: {len(rows)}")
    print(f"Companies: {ticker_count}")
    print(f"AI spend share range: {min(ai_shares):.6f} to {max(ai_shares):.6f}")
    print(f"Average AI spend share: {mean(ai_shares):.6f}")
    print(f"Average forward 4-quarter growth: {mean(forward_growth):.6f}")
    print("")
    print("Sample records:")
    for row in rows:
        print(
            f"{row['ticker']} {row['calendar_year']}Q{row['calendar_quarter']}: "
            f"AI share={float(row['ai_spend_share']):.6f}, "
            f"forward growth={float(row['fwd_4q_rev_growth']):.6f}"
        )


if __name__ == "__main__":
    main()
