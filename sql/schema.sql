-- schema.sql
-- This file can be run with:
-- psql -U your_postgres_user -d cs439_ai_roi -f sql/schema.sql
CREATE TABLE IF NOT EXISTS companies (
    company_id SERIAL PRIMARY KEY,
    cik VARCHAR(10) NOT NULL UNIQUE,
    ticker VARCHAR(16),
    company_name TEXT NOT NULL,
    sector VARCHAR(120),
    fiscal_year_end VARCHAR(10),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS quarterly_financials (
    financial_id SERIAL PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(company_id) ON DELETE CASCADE,
    fiscal_year INTEGER NOT NULL,
    fiscal_quarter INTEGER NOT NULL CHECK (fiscal_quarter BETWEEN 1 AND 4),
    calendar_year INTEGER NOT NULL,
    calendar_quarter INTEGER NOT NULL CHECK (calendar_quarter BETWEEN 1 AND 4),
    period_end_date DATE NOT NULL,
    filed_date DATE,
    form_type VARCHAR(10),
    revenue NUMERIC(20, 2),
    capex NUMERIC(20, 2),
    rnd_expense NUMERIC(20, 2),
    net_income NUMERIC(20, 2),
    ai_spend_proxy NUMERIC(20, 2),
    ai_spend_share NUMERIC(12, 6),
    yoy_rev_growth NUMERIC(12, 6),
    fwd_4q_rev_growth NUMERIC(12, 6),
    is_restated BOOLEAN DEFAULT FALSE,
    CONSTRAINT uq_company_cal_period UNIQUE (company_id, calendar_year, calendar_quarter, period_end_date)
);

CREATE TABLE IF NOT EXISTS analysis_results (
    result_id SERIAL PRIMARY KEY,
    run_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    analysis_type VARCHAR(50) NOT NULL,
    metric_name VARCHAR(100) NOT NULL,
    lag_quarters INTEGER,
    metric_value DOUBLE PRECISION,
    ci_lower DOUBLE PRECISION,
    ci_upper DOUBLE PRECISION,
    p_value DOUBLE PRECISION,
    sample_size INTEGER,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_qf_company_id ON quarterly_financials(company_id);
CREATE INDEX IF NOT EXISTS idx_qf_cal_quarter ON quarterly_financials(calendar_year, calendar_quarter);
CREATE INDEX IF NOT EXISTS idx_qf_period_end ON quarterly_financials(period_end_date);
CREATE INDEX IF NOT EXISTS idx_analysis_type ON analysis_results(analysis_type);
