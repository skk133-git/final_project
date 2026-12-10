# CS 439: AI Spending & Subsequent Revenue Growth

## Overview
This project tests whether corporate AI spending proxies (CapEx and R&D relative to revenue) are associated with subsequent revenue growth across Nasdaq/tech-heavy public companies using SEC EDGAR XBRL data and SQLite.



## Setup
No database server is required. The project uses a local SQLite database at `data/analysis.sqlite3`.
If SEC or Nasdaq access is unavailable, the project uses [fallback_companies.csv](data/fallback_companies.csv) as the company universe. Because that CSV contains company names and identifiers but not SEC financial facts, the project creates clearly marked demo financial rows in SQLite for those fallback companies and uses them to generate all charts. Real SEC data can replace these demo rows after access is restored.
1. Create a virtual environment and install dependencies:
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt


2. Run file:
python run_all.py