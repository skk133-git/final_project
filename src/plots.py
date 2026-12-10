# src/plots.py
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def plot_high_vs_low_growth_over_time(df: pd.DataFrame, out_path: str = "figures/fig1_high_vs_low_growth.png"):
    sub = df.dropna(subset=["ai_spend_share", "yoy_rev_growth", "period_order"]).copy()
    q25 = sub["ai_spend_share"].quantile(0.25)
    q75 = sub["ai_spend_share"].quantile(0.75)

    sub["spend_group"] = np.where(
        sub["ai_spend_share"] >= q75,
        "High AI Spend (Top 25%)",
        np.where(sub["ai_spend_share"] <= q25, "Low AI Spend (Bottom 25%)", None),
    )
    sub = sub.dropna(subset=["spend_group"])

    grouped = (
        sub.groupby(["period_order", "quarter_label", "spend_group"])["yoy_rev_growth"]
        .mean()
        .reset_index()
        .sort_values("period_order")
    )

    fig, ax = plt.subplots(figsize=(10, 5))
    for grp_name, grp_df in grouped.groupby("spend_group"):
        ax.plot(grp_df["quarter_label"], grp_df["yoy_rev_growth"] * 100.0, marker="o", label=grp_name)

    ax.set_title("Average YoY Revenue Growth: High vs. Low AI-Spending Companies")
    ax.set_xlabel("Calendar Quarter")
    ax.set_ylabel("Mean YoY Revenue Growth (%)")
    ax.legend()
    ax.grid(True, alpha=0.3)
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()
    plt.savefig(out_path, dpi=200)
    plt.close()


def plot_spend_vs_future_growth_scatter(df: pd.DataFrame, out_path: str = "figures/fig2_scatter_spend_vs_growth.png"):
    sub = df[["ai_spend_share", "fwd_4q_rev_growth"]].dropna().copy()
    sub = sub[(sub["ai_spend_share"].between(0, 1.5)) & (sub["fwd_4q_rev_growth"].between(-0.5, 2.0))]

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(sub["ai_spend_share"] * 100.0, sub["fwd_4q_rev_growth"] * 100.0, alpha=0.25, s=16)

    if len(sub) > 1:
        slope, intercept = np.polyfit(sub["ai_spend_share"] * 100.0, sub["fwd_4q_rev_growth"] * 100.0, 1)
        x_vals = np.linspace(0, sub["ai_spend_share"].max() * 100.0, 100)
        ax.plot(x_vals, slope * x_vals + intercept, linestyle="--", linewidth=2, label="Linear Fit")
        ax.legend()

    ax.set_title("AI Spending Share vs. 4-Quarter Forward Revenue Growth")
    ax.set_xlabel("AI Spend Proxy Share of Revenue (%)")
    ax.set_ylabel("4-Quarter Forward Revenue Growth (%)")
    ax.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_path, dpi=200)
    plt.close()


def plot_lag_correlations(lag_df: pd.DataFrame, out_path: str = "figures/fig3_lag_correlation.png"):
    fig, ax = plt.subplots(figsize=(8, 5))
    lags = lag_df["lag"].to_numpy()
    r_vals = lag_df["r"].to_numpy()

    ax.plot(lags, r_vals, marker="o", linewidth=2, label="Pearson r")
    if lag_df["ci_low"].notna().all() and lag_df["ci_high"].notna().all():
        ax.fill_between(lags, lag_df["ci_low"].to_numpy(), lag_df["ci_high"].to_numpy(), alpha=0.2, label="95% CI")

    ax.axhline(0, color="black", linewidth=1, linestyle=":")
    ax.set_xticks(lags)
    ax.set_xlabel("Lag (Quarters After AI Spend)")
    ax.set_ylabel("Correlation (r)")
    ax.set_title("Correlation Between AI Spend Share and Future YoY Revenue Growth")
    ax.legend()
    ax.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_path, dpi=200)
    plt.close()


def plot_by_industry(df: pd.DataFrame, out_path: str = "figures/fig4_by_industry.png"):
    sub = df.dropna(subset=["sector", "ai_spend_share", "fwd_4q_rev_growth"]).copy()
    agg = (
        sub.groupby("sector", as_index=False)
        .agg(
            mean_ai_share=("ai_spend_share", "mean"),
            mean_fwd_growth=("fwd_4q_rev_growth", "mean"),
            n=("ai_spend_share", "count"),
        )
    )
    agg = agg[agg["n"] >= 10].sort_values("mean_ai_share", ascending=True)

    fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharey=True)
    axes[0].barh(agg["sector"], agg["mean_ai_share"] * 100.0)
    axes[0].set_title("Mean AI Spend Share (%)")
    axes[0].set_xlabel("Share of Revenue (%)")
    axes[0].grid(True, axis="x", alpha=0.3)

    axes[1].barh(agg["sector"], agg["mean_fwd_growth"] * 100.0)
    axes[1].set_title("Mean 4Q Forward Growth (%)")
    axes[1].set_xlabel("Revenue Growth (%)")
    axes[1].grid(True, axis="x", alpha=0.3)

    plt.suptitle("AI Spending Proxy and Forward Growth by Sector")
    plt.tight_layout()
    plt.savefig(out_path, dpi=200)
    plt.close()


def plot_feature_importance(feat_imp: pd.DataFrame, top_n: int = 12, out_path: str = "figures/fig5_feature_importance.png"):
    top_df = feat_imp.head(top_n).iloc[::-1]

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.barh(top_df["feature"], top_df["importance"])
    ax.set_xlabel("Importance Score")
    ax.set_ylabel("Feature")
    ax.set_title(f"Top {len(top_df)} Random Forest Features (4Q Growth Classifier)")
    ax.grid(True, axis="x", alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_path, dpi=200)
    plt.close()
