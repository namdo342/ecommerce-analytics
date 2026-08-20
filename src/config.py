"""Central paths and tunable parameters.

Everything that I might want to change without digging through the code
lives here. Paths are resolved relative to the repo root so the pipeline
works no matter where it is called from.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
SQL_DIR = ROOT / "sql"
FIG_DIR = ROOT / "outputs" / "figures"
BI_DIR = ROOT / "outputs" / "powerbi"

DB_PATH = PROCESSED_DIR / "olist.db"

# Files expected from the Kaggle Olist download. If they are missing the
# pipeline falls back to generated sample data with the same schema.
REQUIRED_TABLES = {
    "customers": "olist_customers_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
}

# ---------------------------------------------------------------------------
# Analysis parameters
# ---------------------------------------------------------------------------

# A review counts as "poor" at or below this score. Olist reviews are 1-5 and
# the distribution is heavily skewed to 5, so 1-2 is where the real complaints
# sit. 3 is mostly neutral filler and lumping it in dilutes the signal.
POOR_REVIEW_MAX = 2

# Buckets for how late an order arrived versus the date promised at checkout.
# Negative means early. The upper bound of the last bucket is open.
# Edges are left-closed: [-3, 1) catches -2, -1 and 0, so an order arriving
# exactly on the promised date counts as on time rather than one day late.
DELAY_BUCKET_EDGES = [-999, -10, -3, 1, 4, 8, 999]
DELAY_BUCKET_LABELS = [
    "10+ days early",
    "3-10 days early",
    "On time",
    "1-3 days late",
    "4-7 days late",
    "8+ days late",
]

# Buckets that count as meeting the promise, used to split on-time from late.
ON_TIME_BUCKETS = ("10+ days early", "3-10 days early", "On time")

# Number of months of forward activity to track for each acquisition cohort.
COHORT_HORIZON_MONTHS = 11

# Quintiles for RFM. 5 is the standard choice; with fewer customers you would
# drop to 4 or even 3 to keep segment sizes usable.
RFM_BINS = 5


def ensure_dirs() -> None:
    """Create every output directory the pipeline writes into."""
    for path in (RAW_DIR, PROCESSED_DIR, FIG_DIR, BI_DIR):
        path.mkdir(parents=True, exist_ok=True)
