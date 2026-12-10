# CS 439: AI Spending & Subsequent Revenue Growth

## Overview
This project tests whether corporate AI spending proxies (CapEx and R&D relative to revenue) are associated with subsequent revenue growth across Nasdaq/tech-heavy public companies using SEC EDGAR XBRL data and PostgreSQL.



## Setup
 Install and start a PostgreSQL server separately. All dependencies and packages are included in requirements.txt.
1. Create a virtual environment and install dependencies:
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt


2. Run file:
python run_all.py