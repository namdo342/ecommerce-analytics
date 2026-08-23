# E-commerce delivery reliability and customer retention

Where does an online marketplace lose money it could keep? This works through
99,441 orders from the Olist marketplace end to end — fulfilment funnel,
repeat purchase behaviour, customer segmentation — and lands on one
operational lever with a number attached to it.

**Stack:** Python (pandas, matplotlib) · SQL (SQLite, portable to DuckDB and
Postgres) · Power BI

**Data:** [Brazilian E-Commerce Public Dataset by
Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) — 99,441
orders placed between September 2016 and October 2018. All monetary figures
are Brazilian Real (R$).

---

## What came out of it

### 1. Missing the delivery promise is where reviews collapse

An order delivered on time draws a 1–2 star review 11.5% of the time. An
order more than a week late draws one **79.2%** of the time.

![Late delivery versus review score](outputs/figures/delay_vs_review.png)

| Arrival | Orders | Share | Avg review | 1–2 star rate |
|---|---:|---:|---:|---:|
| 10+ days early | 56,905 | 59.4% | 4.32 | 9.0% |
| 3–10 days early | 26,553 | 27.7% | 4.26 | 9.4% |
| On time | 5,985 | 6.3% | 4.11 | 11.5% |
| 1–3 days late | 1,852 | 1.9% | 3.29 | 32.2% |
| 4–7 days late | 1,748 | 1.8% | 2.11 | 67.6% |
| 8+ days late | 2,781 | 2.9% | 1.70 | **79.2%** |

Two things matter about the shape. The curve is close to flat across every
early bucket — arriving ten days early buys almost nothing over arriving on
time. Then it breaks the moment the promise is missed, and it keeps breaking:
32% → 68% → 79%.

So the lever is not "deliver faster". It is "stop orders from crossing the
promised date at all", and above that, "stop late orders from becoming very
late".

Worth flagging: average order value **rises** with lateness, from R$147.50
on time to R$182.92 at 8+ days late. Bigger orders travel further and go wrong
more often. That is a confounder for the causal reading below, and it also
means the exposure is concentrated in the more valuable orders.

### 2. Late delivery tracks the promise buffer, not delivery speed

The obvious hypothesis is that slow lanes miss their dates. The data says
otherwise. Comparing the delivery estimate given at checkout against what
actually happened:

| State | Orders | Actual | Promised | Buffer | Late rate | 1–2 star |
|---|---:|---:|---:|---:|---:|---:|
| AL | 397 | 24.0 d | 32.2 d | **8.2 d** | **21.4%** | 21.1% |
| MA | 717 | 21.1 d | 30.1 d | 9.0 d | 17.4% | 19.9% |
| SE | 335 | 21.0 d | 30.5 d | 9.5 d | 15.2% | 18.9% |
| CE | 1,279 | 20.8 d | 31.0 d | 10.2 d | 13.8% | 17.3% |
| BA | 3,256 | 18.9 d | 29.1 d | 10.2 d | 12.2% | 17.0% |
| PI | 476 | 19.0 d | 29.7 d | 10.7 d | 13.9% | 16.1% |
| RJ | 12,350 | 14.9 d | 26.0 d | 11.2 d | 12.1% | 18.4% |
| RR | 41 | 29.0 d | 45.6 d | **16.7 d** | 12.2% | 14.6% |

Read RR against AL. **RR is the slowest lane in the table at 29 days, and
still misses its promise less often than AL at 24 days** — because RR is quoted
a 16.7 day buffer and AL only 8.2. Sorting by delivery speed would have put
RR at the bottom of the priority list and hidden the actual problem.

RJ is the outlier the buffer story does not explain: an 11.2 day buffer and a
12.1% late rate, yet a poor-review rate of 18.4% — worse than BA and CE, which
are slower and later. Something other than timing is driving dissatisfaction
in Rio. Not resolved here.

RR carries only 41 orders, so treat it as an illustration rather than
evidence. The pattern holds across the larger states too.

### 3. This is an acquisition business, not a retention business

Only **3.1%** of customers ever place a second order. Weighted across
cohorts, **0.5%** come back in the month after their first purchase.

![Cohort retention](outputs/figures/cohort_retention.png)

The triangle is effectively empty past column zero, and that reframes finding 1
above. If customers rarely return regardless, "revenue lost to churn" is the
wrong lens. The review score itself is the asset, because on a marketplace it
is what the *next* buyer reads.

A note on how this number is computed: an unweighted mean across cohorts gives
5.2% rather than 0.5%. The 2016 cohorts contain a handful of customers each —
one of them has a single customer — and an unweighted average lets a
one-customer cohort count for as much as a seven-thousand-customer one. The
tell was that month-1 retention came out *higher* than the all-time repeat
rate, which is impossible. It is weighted by cohort size now.

### 4. Revenue is concentrated in a small group

The Champions segment is 16.4% of customers and 30.4% of revenue.

![RFM segments](outputs/figures/rfm_segments.png)

## The recommendation

**Widen the delivery estimate on lanes with a thin buffer, starting with AL,
MA and SE.** This costs nothing operationally — it is a change to what is
promised at checkout, not to how anything is shipped.

Sizing it, with the arithmetic exposed:

| Component | Value |
|---|---|
| Delivered orders with a review | 95,824 |
| Late orders | 6,381 (6.7%) |
| 1–2 star rate, on time | 9.3% |
| 1–2 star rate, late | 62.4% |
| Gap | 53.1 pp |
| Excess poor reviews attributable to lateness | ~3,390 |
| Assumed share of poor reviewers who do not return | 30% |
| Average order value | R$159.60 |
| **Revenue at risk** | **~R$162,000** |
| **Recovered if the late rate halves** | **~R$81,000** |

That is roughly 1.1% of the R$15.3M total in the dataset. Modest as a
headline, but it comes from a pricing-page copy change rather than capital
expenditure, so the return on effort is high.

The 30% churn figure is an **assumption, not a measurement** — this dataset
cannot observe it. It lives in one place in `src/analysis.py` so it can be
moved and the answer moves with it. Anyone who disagrees can substitute their
own number without touching the rest of the pipeline.

## What this analysis cannot tell you

- **It is observational.** Late orders differ from on-time ones in ways beyond
  timing: they travel further, and they are worth more (R$183 vs R$148). The
  53pp gap is an upper bound on the effect of lateness alone, not a causal
  estimate. Establishing causality would need the promised date to vary
  independently of everything else, which it does not here.
- **Only one purchase channel is visible.** There is no clickstream, so the
  funnel is a fulfilment funnel, not a browse-to-buy funnel. Pre-checkout
  drop-off is invisible.
- **No cost or margin data**, so everything is revenue, not contribution. A
  recommendation framed on profit would need seller economics.
- **Review coverage is 99.2%, but non-response is not random.** The 652
  delivered orders with no review are late at 23.6%, against 6.7% overall. If
  those customers would have rated poorly, the effect of lateness measured here
  is understated rather than overstated.
- **RR and the smaller northern states carry few orders.** Anything cut by
  state below ~300 orders is indicative only; the query filters below 30.

## How it is put together

```
run_pipeline.py            orchestration: build, analyse, export
src/
  config.py                paths and every tunable parameter
  fetch_kaggle.py          pulls the export into data/raw/
  validate_raw.py          preflight checks on a new export
  generate_sample_data.py  stand-in dataset so a fresh clone runs
  build_db.py              CSV -> SQLite, derives all date columns
  analysis.py              runs the SQL, computes the impact estimate
  figures.py               charts for this README
sql/
  01_fulfilment_funnel.sql     stage funnel, LAG for step conversion
  02_cohort_retention.sql      cohort triangle, running revenue per customer
  03_rfm_segmentation.sql      NTILE quintiles, segment CASE logic
  04_delivery_vs_review.sql    delay buckets vs review outcome
tests/test_analysis.py     14 checks, incl. pandas recomputation
outputs/
  figures/                 PNGs used above
  powerbi/                 flat CSVs consumed by the report
  screenshot/
```

**Why dates are derived in Python, not SQL.** Every date calculation happens
once in `build_db.py` and lands as a plain column (`purchase_month`,
`delay_days`, `months_since_first`, `days_to_snapshot`). The SQL then needs
only `GROUP BY` and window functions, which behave identically on SQLite,
DuckDB and Postgres. Doing it the other way round means rewriting every query
when the warehouse changes.

**Why Power BI reads CSVs, not the database.** The modelling layer stays in
this repo under version control; the report handles presentation only.
Swapping SQLite for a real warehouse means editing `build_db.py` and nothing
downstream.

**One parsing trap worth naming.** `pd.to_datetime` infers a single format
from the first non-null value. Under `errors="coerce"` every row that does not
match becomes `NaT` silently, and those rows leave the analysis without a
warning. The loader uses `format="mixed"` and counts what still fails to
parse, so the loss is visible instead of invisible.

## Running it

```bash
git clone <this repo>
cd ecommerce-analytics
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m src.validate_raw     # schema, keys, dates, known quirks
python run_pipeline.py --rebuild
python -m pytest -q            # 14 checks
```

Getting the data — either let the helper do it:

```bash
pip install kagglehub
python -m src.fetch_kaggle
```

or download the zip from the dataset page and unzip these five files into
`data/raw/`:

```
olist_customers_dataset.csv      olist_order_payments_dataset.csv
olist_orders_dataset.csv         olist_order_reviews_dataset.csv
olist_order_items_dataset.csv
```

The raw CSVs are gitignored — the dataset is ~120MB and is not redistributed
here. With no data present the pipeline generates a schema-compatible sample
so a fresh clone still runs; every figure on this page comes from the real
export.

`validate_raw` separates **blockers** (duplicate keys, missing columns) from
**quirks** that are expected and handled. On the real export it reports 551
duplicate reviews and 8 orders marked delivered with no delivery timestamp.

| Flag | Effect |
|---|---|
| `--rebuild` | drop and rebuild the database |
| `--skip-figures` | data and CSV exports only |

## Power BI report

## Power BI report

`outputs/powerbi/` holds the flat CSVs the report reads, the `.pbix` file and
screenshots. `fct_orders` is the fact table at order grain; the other files are
pre-aggregated results from the SQL queries and are used directly rather than
joined, since they sit at a different grain.

### Delivery

![Delivery analysis](outputs/powerbi/screenshot/Delivery.png)

The headline page. Poor-review rate by arrival bucket, and late-delivery rate
against the promise buffer by state.

### Impact

![Impact](outputs/powerbi/screenshot/Impact.png)

The churn assumption is a slider rather than a constant baked into the report.
At 30% the exposure is R$162,000; at 10% it is R$54,000. The conclusion that
late delivery costs real money holds across the range, but the size of the
number does not — which is the point of showing it.

### Customers

![Customers](outputs/powerbi/screenshot/Customers.png)

Repeat purchase is 3.1%. Champions are 16.4% of customers and 30.4% of
revenue; At risk — customers who spent well but have not returned — carries
another 29.4%.

### Overview

![Overview](outputs/powerbi/screenshot/Overview.png)

Volume, revenue, late rate and poor-review rate, filterable by state.

### Reconciling DAX against the pipeline

Every rate on the report is computed over the same population the SQL uses:
delivered orders that carry a review. Getting there took two corrections worth
recording.

The first version filtered only on delivery and returned 6.77% against the
pipeline's 6.66%. The 652-order gap turned out to be delivered orders with no
review — and those orders are late at 23.6% against 6.7% overall, which is the
non-response finding noted above.

The second was subtler. Writing `CALCULATE([Poor Review %], delay_days >= 8)`
returned the unfiltered value, because a boolean filter argument implicitly
clears existing filters on the same column, so the inner measure's own
`delay_days` filter overwrote the outer one. Related trap: `BLANK() <= 2`
evaluates as true in DAX, so a naive `review_score <= 2` counts orders with no
review as poor ones. Both are fixed by writing the filters flat in a single
`CALCULATE` rather than nesting.
