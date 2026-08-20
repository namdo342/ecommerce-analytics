"""Charts for the README. Power BI handles the interactive side.

Kept deliberately plain: no seaborn, no styling beyond what is needed to read
the numbers. These exist so someone browsing the repo sees the findings
without cloning it.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")  # no display in CI or on a headless box

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src import config

INK = "#2f2f2c"
ACCENT = "#2a78d6"
WARN = "#d03b3b"


def _style(ax) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#c9c8c1")
    ax.tick_params(colors=INK, labelsize=9)
    ax.yaxis.grid(True, color="#e8e7e1", linewidth=0.8)
    ax.set_axisbelow(True)


def funnel_chart(df: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7, 3.4))
    ax.barh(df["stage"], df["orders"], color=ACCENT, height=0.6)
    ax.invert_yaxis()
    for _, row in df.iterrows():
        label = f"{row['orders']:,.0f}  ({row['pct_of_all_orders']:.1f}%)"
        ax.text(row["orders"] * 1.01, row["stage"], label, va="center", fontsize=9, color=INK)
    ax.set_xlim(0, df["orders"].max() * 1.22)
    ax.set_xlabel("Orders")
    ax.set_title("Fulfilment funnel", loc="left", fontsize=11, color=INK)
    _style(ax)
    ax.xaxis.grid(False)
    fig.tight_layout()
    fig.savefig(config.FIG_DIR / "funnel.png", dpi=150)
    plt.close(fig)


def delay_review_chart(df: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    order = config.DELAY_BUCKET_LABELS
    df = df.set_index("delay_bucket").reindex(order).dropna(how="all").reset_index()

    colors = [WARN if "late" in b else ACCENT for b in df["delay_bucket"]]
    ax.bar(df["delay_bucket"], df["poor_review_pct"], color=colors, width=0.62)
    for x, y, n in zip(df["delay_bucket"], df["poor_review_pct"], df["orders"]):
        ax.text(x, y + 1.4, f"{y:.1f}%", ha="center", fontsize=9, color=INK)
        ax.text(x, y + 5.2, f"n={n:,.0f}", ha="center", fontsize=7.5, color="#8a8983")

    ax.set_ylabel("Share of 1-2 star reviews")
    ax.set_ylim(0, max(df["poor_review_pct"]) * 1.32)
    ax.set_title("Poor reviews rise sharply once an order misses its promise",
                 loc="left", fontsize=11, color=INK)
    plt.xticks(rotation=20, ha="right")
    _style(ax)
    fig.tight_layout()
    fig.savefig(config.FIG_DIR / "delay_vs_review.png", dpi=150)
    plt.close(fig)


def cohort_heatmap(triangle: pd.DataFrame) -> None:
    # Drop month 0: it is 100% by construction and its colour swamps the rest.
    data = triangle.drop(columns=[0], errors="ignore")
    fig, ax = plt.subplots(figsize=(8, 4.6))
    im = ax.imshow(data.values, cmap="Blues", aspect="auto", vmin=0,
                   vmax=np.nanpercentile(data.values, 97))

    ax.set_xticks(range(data.shape[1]))
    ax.set_xticklabels(data.columns)
    ax.set_yticks(range(data.shape[0]))
    ax.set_yticklabels(data.index, fontsize=8)
    ax.set_xlabel("Months since first order")
    ax.set_title("Repeat purchase rate by acquisition cohort (%)",
                 loc="left", fontsize=11, color=INK)

    for i in range(data.shape[0]):
        for j in range(data.shape[1]):
            v = data.values[i, j]
            if not np.isnan(v):
                ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=7,
                        color="white" if v > np.nanpercentile(data.values, 80) else INK)

    fig.colorbar(im, ax=ax, shrink=0.8, label="% of cohort ordering again")
    ax.tick_params(colors=INK)
    fig.tight_layout()
    fig.savefig(config.FIG_DIR / "cohort_retention.png", dpi=150)
    plt.close(fig)


def rfm_chart(summary: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    s = summary.sort_values("pct_of_revenue")
    y = np.arange(len(s))
    ax.barh(y - 0.19, s["pct_of_customers"], height=0.36, color="#b5d4f4", label="% of customers")
    ax.barh(y + 0.19, s["pct_of_revenue"], height=0.36, color=ACCENT, label="% of revenue")
    ax.set_yticks(y)
    ax.set_yticklabels(s["segment"], fontsize=9)
    ax.set_xlabel("Share (%)")
    ax.set_title("RFM segments: customer share vs revenue share",
                 loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=9)
    _style(ax)
    ax.yaxis.grid(False)
    ax.xaxis.grid(True, color="#e8e7e1", linewidth=0.8)
    fig.tight_layout()
    fig.savefig(config.FIG_DIR / "rfm_segments.png", dpi=150)
    plt.close(fig)


def state_chart(df: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 4))
    d = df[df["orders"] >= 200]
    sc = ax.scatter(d["promise_buffer_days"], d["late_rate_pct"],
                    s=d["orders"] / 60 + 25, color=ACCENT, alpha=0.65,
                    edgecolor="white", linewidth=0.8)
    for _, r in d.iterrows():
        ax.annotate(r["state"], (r["promise_buffer_days"], r["late_rate_pct"]),
                    fontsize=8, xytext=(4, 4), textcoords="offset points", color=INK)
    ax.set_xlabel("Promise buffer (promised days minus actual days)")
    ax.set_ylabel("Late delivery rate (%)")
    ax.set_title("Lanes with a thin buffer miss their promise, "
                 "regardless of how fast they are",
                 loc="left", fontsize=11, color=INK)
    _style(ax)
    fig.tight_layout()
    fig.savefig(config.FIG_DIR / "state_delivery.png", dpi=150)
    plt.close(fig)
    

def build_all(funnel_df, delay_df, triangle, rfm_sum, state_df) -> None:
    config.ensure_dirs()
    funnel_chart(funnel_df)
    delay_review_chart(delay_df)
    cohort_heatmap(triangle)
    rfm_chart(rfm_sum)
    state_chart(state_df)
    print(f"Wrote 5 figures to {config.FIG_DIR}")
