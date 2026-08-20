"""Generate a stand-in dataset with the same schema as the Olist export.

Why this exists: the real dataset is ~120MB on Kaggle and needs an account,
so cloning the repo and running the pipeline would otherwise fail on a fresh
machine. This writes CSVs with identical column names and dtypes into
data/raw/ so everything downstream is exercised end to end.

The numbers are made up but the *structure* is not: delivery delay drives
review scores, freight cost rises with distance, and repeat purchasing is
rare. Those are the relationships the analysis is looking for, so a fixture
that lacked them would make the pipeline look broken.

Real results in the README come from the Kaggle data, not from this.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src import config

RNG_SEED = 20260415

# Rough share of Brazilian orders by state, plus a per-state handicap on
# delivery time. SP is the logistics hub so it is fast; the north is slow.
STATES = {
    "SP": (0.42, -1.5),
    "RJ": (0.13, 0.5),
    "MG": (0.12, 0.0),
    "RS": (0.06, 1.5),
    "PR": (0.05, 1.0),
    "SC": (0.04, 1.2),
    "BA": (0.04, 3.0),
    "DF": (0.03, 2.0),
    "GO": (0.03, 2.5),
    "ES": (0.02, 1.0),
    "PE": (0.02, 3.5),
    "CE": (0.02, 4.0),
    "PA": (0.02, 5.5),
}

# Categories live in olist_products_dataset.csv in the real export, keyed by
# product_id. Kept here only so the generated product ids look plausible.
CATEGORIES = [
    "cama_mesa_banho",
    "beleza_saude",
    "esporte_lazer",
    "moveis_decoracao",
    "informatica_acessorios",
    "utilidades_domesticas",
    "relogios_presentes",
    "telefonia",
    "ferramentas_jardim",
    "automotivo",
]

PAYMENT_TYPES = ["credit_card", "boleto", "voucher", "debit_card"]
PAYMENT_WEIGHTS = [0.74, 0.19, 0.05, 0.02]


def _hex_id(rng: np.random.Generator, n: int, prefix: str) -> np.ndarray:
    """Olist ids are 32-char hashes. Mimic the shape so column widths match."""
    raw = rng.integers(0, 16, size=(n, 24))
    body = np.array(["".join(f"{d:x}" for d in row) for row in raw])
    return np.char.add(prefix, body)


def generate(n_customers: int = 8000, seed: int = RNG_SEED) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)

    # -- customers ---------------------------------------------------------
    unique_ids = _hex_id(rng, n_customers, "u")
    state_names = list(STATES)
    state_probs = np.array([STATES[s][0] for s in state_names])
    state_probs = state_probs / state_probs.sum()
    cust_state = rng.choice(state_names, size=n_customers, p=state_probs)

    # -- decide how many orders each customer places -----------------------
    # Most people buy once. A long tail buys more. This is the shape that
    # makes the cohort chart flat, which is itself the finding.
    n_orders_per_cust = rng.choice([1, 2, 3, 4], size=n_customers, p=[0.86, 0.10, 0.03, 0.01])
    total_orders = int(n_orders_per_cust.sum())

    cust_index = np.repeat(np.arange(n_customers), n_orders_per_cust)

    # Olist issues a fresh customer_id per order and keeps customer_unique_id
    # stable. Reproducing that quirk matters: joining on the wrong one is the
    # single most common mistake with this dataset.
    customers = pd.DataFrame(
        {
            "customer_id": _hex_id(rng, total_orders, "c"),
            "customer_unique_id": unique_ids[cust_index],
            "customer_zip_code_prefix": rng.integers(1000, 99999, total_orders),
            "customer_city": "city_" + cust_state[cust_index].astype(object),
            "customer_state": cust_state[cust_index],
        }
    )

    # -- order timestamps --------------------------------------------------
    start = pd.Timestamp("2017-01-01")
    span_days = 545  # roughly 18 months

    # First purchase date per customer, then later orders sit after it.
    first_offset = rng.integers(0, span_days - 60, size=n_customers)
    offsets = np.empty(total_orders, dtype=float)
    pos = 0
    for i, k in enumerate(n_orders_per_cust):
        base = first_offset[i]
        offsets[pos] = base
        for j in range(1, k):
            gap = rng.gamma(shape=2.0, scale=45.0)
            base = min(base + gap, span_days)
            offsets[pos + j] = base
        pos += k

    purchase = start + pd.to_timedelta(offsets, unit="D")
    purchase += pd.to_timedelta(rng.integers(0, 24 * 60, total_orders), unit="m")

    # -- order status ------------------------------------------------------
    status = rng.choice(
        ["delivered", "shipped", "canceled", "invoiced", "processing", "unavailable"],
        size=total_orders,
        p=[0.918, 0.022, 0.026, 0.014, 0.014, 0.006],
    )

    # -- delivery timing ---------------------------------------------------
    state_handicap = np.array([STATES[s][1] for s in customers["customer_state"]])
    promised_days = np.clip(rng.normal(23 + state_handicap, 6), 6, 60)
    estimated = purchase + pd.to_timedelta(promised_days.round(), unit="D")

    # Base transit time, plus an occasional logistics failure that adds a long
    # tail. Without the second term almost nothing ever breaches the promise
    # and the delay analysis has nothing to find.
    base_transit = rng.gamma(shape=4.0, scale=2.9, size=total_orders)
    failure = rng.random(total_orders) < 0.11
    failure_extra = np.where(failure, rng.gamma(shape=2.2, scale=7.5, size=total_orders), 0.0)

    actual_days = np.clip(base_transit + failure_extra + 2 + state_handicap * 1.4, 1, 190)
    delivered = purchase + pd.to_timedelta(actual_days.round(), unit="D")

    approved = purchase + pd.to_timedelta(rng.gamma(1.4, 0.5, total_orders), unit="D")
    carrier = purchase + pd.to_timedelta(
        np.clip(actual_days * rng.uniform(0.25, 0.6, total_orders), 1, None), unit="D"
    )

    not_delivered = status != "delivered"
    delivered_ser = pd.Series(delivered)
    delivered_ser[not_delivered] = pd.NaT
    carrier_ser = pd.Series(carrier)
    carrier_ser[np.isin(status, ["canceled", "invoiced", "processing", "unavailable"])] = pd.NaT

    orders = pd.DataFrame(
        {
            "order_id": _hex_id(rng, total_orders, "o"),
            "customer_id": customers["customer_id"],
            "order_status": status,
            "order_purchase_timestamp": purchase,
            "order_approved_at": approved,
            "order_delivered_carrier_date": carrier_ser,
            "order_delivered_customer_date": delivered_ser,
            "order_estimated_delivery_date": estimated,
        }
    )

    # -- order items -------------------------------------------------------
    items_per_order = rng.choice([1, 2, 3, 4], size=total_orders, p=[0.87, 0.09, 0.03, 0.01])
    order_index = np.repeat(np.arange(total_orders), items_per_order)
    n_items = int(items_per_order.sum())

    price = np.round(rng.lognormal(mean=4.0, sigma=0.85, size=n_items), 2)
    price = np.clip(price, 4.0, 6000.0)
    # Freight scales with the same state handicap that slows delivery down.
    freight_base = 15 + np.array(
        [STATES[s][1] for s in customers["customer_state"].values[order_index]]
    ) * 2.4
    freight = np.round(np.clip(rng.normal(freight_base, 5), 0, None), 2)

    order_items = pd.DataFrame(
        {
            "order_id": orders["order_id"].values[order_index],
            "order_item_id": np.concatenate([np.arange(1, k + 1) for k in items_per_order]),
            "product_id": _hex_id(rng, n_items, "p"),
            "seller_id": _hex_id(rng, n_items, "s"),
            "shipping_limit_date": orders["order_purchase_timestamp"].values[order_index]
            + pd.to_timedelta(rng.integers(2, 10, n_items), unit="D"),
            "price": price,
            "freight_value": freight,
        }
    )

    # -- payments ----------------------------------------------------------
    order_value = order_items.groupby("order_id", as_index=False)[["price", "freight_value"]].sum()
    order_value["payment_value"] = (order_value["price"] + order_value["freight_value"]).round(2)

    payments = pd.DataFrame(
        {
            "order_id": order_value["order_id"],
            "payment_sequential": 1,
            "payment_type": rng.choice(PAYMENT_TYPES, len(order_value), p=PAYMENT_WEIGHTS),
            "payment_installments": rng.choice(
                [1, 2, 3, 4, 6, 10], len(order_value), p=[0.51, 0.12, 0.13, 0.08, 0.10, 0.06]
            ),
            "payment_value": order_value["payment_value"],
        }
    )

    # -- reviews -----------------------------------------------------------
    # This is the relationship the whole project hangs on, so it is explicit:
    # score falls as the order runs past the promised date.
    delay = (delivered_ser - orders["order_estimated_delivery_date"]).dt.days
    delay_filled = delay.fillna(0).to_numpy()

    latent = 4.42 - 0.135 * np.clip(delay_filled, 0, 45) + rng.normal(0, 1.05, total_orders)
    latent -= np.where(status == "canceled", 2.6, 0.0)
    score = np.clip(np.round(latent), 1, 5).astype(int)

    has_review = rng.random(total_orders) < 0.87
    review_created = orders["order_delivered_customer_date"].fillna(
        orders["order_purchase_timestamp"] + pd.Timedelta(days=30)
    ) + pd.to_timedelta(rng.integers(1, 5, total_orders), unit="D")

    reviews = pd.DataFrame(
        {
            "review_id": _hex_id(rng, total_orders, "r"),
            "order_id": orders["order_id"],
            "review_score": score,
            "review_comment_title": "",
            "review_comment_message": "",
            "review_creation_date": review_created,
            "review_answer_timestamp": review_created
            + pd.to_timedelta(rng.integers(1, 6, total_orders), unit="D"),
        }
    )[has_review]

    return {
        "customers": customers,
        "orders": orders,
        "order_items": order_items,
        "order_payments": payments,
        "order_reviews": reviews,
    }


def write_csvs(seed: int = RNG_SEED) -> None:
    config.ensure_dirs()
    frames = generate(seed=seed)
    for table, filename in config.REQUIRED_TABLES.items():
        frames[table].to_csv(config.RAW_DIR / filename, index=False)
    print(f"Wrote {len(frames)} sample CSVs to {config.RAW_DIR}")


if __name__ == "__main__":
    write_csvs()
