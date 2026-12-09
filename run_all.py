# run_all.py
from pathlib import Path
import psycopg2
import requests

from src.config import get_database_config
from src.analysis import (
    format_results_table,
    load_panel_data,
    run_high_low_ttest,
    run_lag_correlations,
    save_results_to_db,
    train_and_evaluate_rf,
)
from src.fetch_universe import build_companies_csv
from src.pipeline import load_companies_csv, upsert_companies_and_financials
from src.plots import (
    plot_by_industry,
    plot_feature_importance,
    plot_high_vs_low_growth_over_time,
    plot_lag_correlations,
    plot_spend_vs_future_growth_scatter,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
FIGURES_DIR = BASE_DIR / "figures"
SCHEMA_PATH = BASE_DIR / "sql" / "schema.sql"
COMPANIES_CSV = DATA_DIR / "companies.csv"
FALLBACK_CSV = DATA_DIR / "fallback_companies.csv"

DB_CONFIG = get_database_config()


def apply_schema(conn, schema_file: Path = SCHEMA_PATH) -> None:
    if schema_file.exists():
        sql_text = schema_file.read_text(encoding="utf-8")
        with conn.cursor() as cur:
            cur.execute(sql_text)
        conn.commit()


def ensure_companies_csv() -> None:
    try:
        build_companies_csv(output_path=str(COMPANIES_CSV), max_companies=800)
    except (requests.RequestException, RuntimeError) as exc:
        available_csv = next(
            (path for path in (COMPANIES_CSV, FALLBACK_CSV) if path.is_file()),
            None,
        )
        if available_csv is None:
            raise RuntimeError(
                "Could not download the company universe and no local company CSV "
                "is available. If SEC returned HTTP 403, wait for its rate limit "
                "to clear and try again, or provide data/fallback_companies.csv."
            ) from exc

        if available_csv != COMPANIES_CSV:
            COMPANIES_CSV.write_text(
                available_csv.read_text(encoding="utf-8"), encoding="utf-8"
            )
        print(f"[WARN] Using local company list at {available_csv}: {exc}")


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    ensure_companies_csv()

    companies_df = load_companies_csv(COMPANIES_CSV)
    with psycopg2.connect(**DB_CONFIG) as conn:
        apply_schema(conn)
        total_rows = upsert_companies_and_financials(conn, companies_df)
        print(f"Loaded/updated {total_rows} quarterly rows.")

        panel = load_panel_data(conn)
        if panel.empty:
            raise RuntimeError(
                "No quarterly financial data is available. Wait for SEC access "
                "to recover or load financial data before running the analysis."
            )
        lag_df = run_lag_correlations(panel, max_lag=4)
        ttest_res = run_high_low_ttest(panel)
        rf_metrics, feat_imp = train_and_evaluate_rf(panel)
        save_results_to_db(conn, lag_df, ttest_res, rf_metrics, feat_imp)
        print("\n" + format_results_table(ttest_res, rf_metrics))

    plot_high_vs_low_growth_over_time(panel, out_path=str(FIGURES_DIR / "fig1_high_vs_low_growth.png"))
    plot_spend_vs_future_growth_scatter(panel, out_path=str(FIGURES_DIR / "fig2_scatter_spend_vs_growth.png"))
    plot_lag_correlations(lag_df, out_path=str(FIGURES_DIR / "fig3_lag_correlation.png"))
    plot_by_industry(panel, out_path=str(FIGURES_DIR / "fig4_by_industry.png"))
    plot_feature_importance(feat_imp, out_path=str(FIGURES_DIR / "fig5_feature_importance.png"))
    print(f"Finished analysis and saved charts to {FIGURES_DIR}.")


if __name__ == "__main__":
    main()
