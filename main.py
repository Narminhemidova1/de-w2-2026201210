
import pandas as pd
import polars as pl
import time
from pathlib import Path

STUDENT_ID = "2026201210"
CUTOFF_DATE = pd.Timestamp("2026-12-31")

CUSTOMERS_FILE = f"customers_{STUDENT_ID}.jsonl"
ORDERS_FILE = f"orders_{STUDENT_ID}.csv"

cleaning_log = []



def log_step(step, before, after, reason, affected=None):
    cleaning_log.append({
        "addım": step,
        "əvvəl_sətir": before,
        "sonra_sətir": after,
        "təsir_edən_sətir": before - after if affected is None else affected,
        "səbəb": reason
    })



def normalize_city(series):
    return (
        series.astype("string")
        .str.strip()
        .str.upper()
        .replace({
            "BAKU": "BAKI",
            "GENCE": "GƏNCƏ",
            "GANJA": "GƏNCƏ",
            "SUMGAIT": "SUMQAYIT",
            "LANKARAN": "LƏNKƏRAN"
        })
    )


def clean_pandas(customers_raw, orders_raw):
    log = []

    customers = customers_raw.copy()
    orders = orders_raw.copy()

    # CUSTOMER CLEANING

    before = len(customers)
    customers["city"] = normalize_city(customers["city"])
    log.append(("Normalize customer cities", before, len(customers),
                "City spelling and formatting standardized"))

    before = len(customers)
    customers = customers.drop_duplicates(subset=["customer_id"], keep="first")
    log.append(("Remove duplicate customer IDs", before, len(customers),
                "One record per customer ID"))

    before = len(customers)
    customers["phone"] = (
        customers["phone"].astype("string")
        .str.replace(r"\D", "", regex=True)
    )
    log.append(("Normalize phone numbers", before, len(customers),
                "Remove non-digit characters"))

    # ORDER CLEANING

    before = len(orders)
    orders = orders.drop_duplicates(subset=["order_id"], keep="first")
    log.append(("Remove duplicate orders", before, len(orders),
                "One record per order ID"))

    before = len(orders)
    orders["status"] = orders["status"].astype("string").str.strip().str.lower()
    log.append(("Normalize order status", before, len(orders),
                "Convert status values to lowercase"))

    before = len(orders)
    orders["amount"] = pd.to_numeric(orders["amount"], errors="coerce")
    orders = orders.dropna(subset=["amount"])
    log.append(("Remove missing or invalid amounts", before, len(orders),
                "Amount must be numeric and non-missing"))

    before = len(orders)
    orders = orders[orders["amount"] > 0]
    log.append(("Remove non-positive amounts", before, len(orders),
                "Order amount must be greater than zero"))

    before = len(orders)
    orders["order_date"] = pd.to_datetime(
        orders["order_date"], format="%d.%m.%Y", errors="coerce"
    )
    orders = orders.dropna(subset=["order_date"])
    log.append(("Remove invalid dates", before, len(orders),
                "Order date must be valid"))

    before = len(orders)
    orders = orders[orders["order_date"] <= CUTOFF_DATE]
    log.append(("Remove future dates", before, len(orders),
                "Exclude dates after 2026-12-31"))

    # MERGE

    merged = orders.merge(
        customers,
        on="customer_id",
        how="left",
        validate="many_to_one",
        indicator=True
    )

    unmatched = (merged["_merge"] == "left_only").sum()
    merged = merged[merged["_merge"] == "both"].drop(columns="_merge")

    return customers, orders, merged, log, unmatched


def pandas_analytics(merged):
    completed = merged[merged["status"] == "completed"].copy()

    completed["month"] = completed["order_date"].dt.strftime("%Y-%m")

    pivot = completed.pivot_table(
        index="city",
        columns="month",
        values="amount",
        aggfunc="sum",
        fill_value=0
    )

    customer_dates = (
        merged.groupby("customer_id")["order_date"]
        .apply(lambda dates: dates.sort_values().drop_duplicates().tolist())
    )

    intervals = [
        (dates[1] - dates[0]).days
        for dates in customer_dates
        if len(dates) >= 2
    ]

    median_days = pd.Series(intervals).median() if intervals else None

    revenue = (
        completed.groupby(["city", "month"], as_index=False)["amount"]
        .sum()
        .rename(columns={"amount": "revenue"})
    )

    if not revenue.empty:
        top_row = revenue.loc[revenue["revenue"].idxmax()]
        top_result = (top_row["month"], top_row["city"])
    else:
        top_result = None

    return pivot, median_days, top_result, revenue


def build_polars_query():
    customers = (
        pl.scan_ndjson(CUSTOMERS_FILE)
        .with_columns(
            pl.col("city")
            .cast(pl.Utf8)
            .str.strip_chars()
            .str.to_uppercase()
            .alias("city")
        )
        .with_columns(
            pl.col("city")
            .str.replace_all("BAKU", "BAKI")
            .str.replace_all("GENCE", "GƏNCƏ")
            .str.replace_all("GANJA", "GƏNCƏ")
            .str.replace_all("SUMGAIT", "SUMQAYIT")
            .str.replace_all("LANKARAN", "LƏNKƏRAN")
        )
        .with_columns(
            pl.col("phone")
            .cast(pl.Utf8)
            .str.replace_all(r"[^0-9]", "")
            .alias("phone")
        )
        .unique(subset=["customer_id"], keep="first", maintain_order=True)
    )

    orders = (
        pl.scan_csv(ORDERS_FILE)
        .unique(subset=["order_id"], keep="first", maintain_order=True)
        .with_columns(
            pl.col("status")
            .cast(pl.Utf8)
            .str.strip_chars()
            .str.to_lowercase(),
            pl.col("amount").cast(pl.Float64, strict=False),
            pl.col("order_date")
            .str.to_date("%d.%m.%Y", strict=False)
        )
        .filter(
            pl.col("amount").is_not_null()
            & (pl.col("amount") > 0)
            & pl.col("order_date").is_not_null()
            & (pl.col("order_date") <= pl.date(2026, 12, 31))
        )
    )

    merged = orders.join(
        customers,
        on="customer_id",
        how="inner"
    )

    completed_revenue = (
        merged
        .filter(pl.col("status") == "completed")
        .with_columns(
            pl.col("order_date").dt.strftime("%Y-%m").alias("month")
        )
        .group_by(["city", "month"])
        .agg(pl.col("amount").sum().alias("revenue"))
        .sort(["city", "month"])
    )

    return completed_revenue


# ============================================================
# 1. READ INITIAL DATA
# ============================================================

print("=" * 60)
print("INITIAL DATA")
print("=" * 60)

customers_raw = pd.read_json(CUSTOMERS_FILE, lines=True)
orders_raw = pd.read_csv(ORDERS_FILE)

print("CUSTOMERS:", customers_raw.shape)
print("ORDERS:", orders_raw.shape)

print("\nCUSTOMERS INFO")
customers_raw.info()

print("\nORDERS INFO")
orders_raw.info()

print("\nMISSING VALUES")
print("Customers:\n", customers_raw.isna().sum())
print("Orders:\n", orders_raw.isna().sum())

print("\nDUPLICATES")
print("Full customer duplicates:", customers_raw.duplicated().sum())
print("Duplicate customer IDs:", customers_raw.duplicated(subset=["customer_id"]).sum())
print("Full order duplicates:", orders_raw.duplicated().sum())
print("Duplicate order IDs:", orders_raw.duplicated(subset=["order_id"]).sum())

print("\nCITY VALUES")
print(customers_raw["city"].value_counts())

print("\nORDER STATUS")
print(orders_raw["status"].value_counts())

print("\nRANDOM SAMPLE")
print(orders_raw.sample(15, random_state=1))


# ============================================================
# 2. DATA QUALITY CHECKS
# ============================================================

print("\n" + "=" * 60)
print("DATA QUALITY CHECKS")
print("=" * 60)

print("\n1. COMPLETENESS")
print("Missing customer emails:", customers_raw["email"].isna().sum())
print("Missing order amounts:", orders_raw["amount"].isna().sum())

print("\n2. UNIQUENESS")
print("Duplicate customer IDs:",
      customers_raw.duplicated(subset=["customer_id"]).sum())
print("Duplicate order rows:", orders_raw.duplicated().sum())

print("\n3. VALIDITY")
amounts = pd.to_numeric(orders_raw["amount"], errors="coerce")
print("Invalid or missing amounts:", amounts.isna().sum())
print("Non-positive amounts:", (amounts <= 0).sum())

dates = pd.to_datetime(
    orders_raw["order_date"], format="%d.%m.%Y", errors="coerce"
)
print("Invalid dates:", dates.isna().sum())

print("\n4. CONSISTENCY")
print("Different raw city values:", customers_raw["city"].nunique())
print("Different raw status values:", orders_raw["status"].nunique())

print("\n5. TIMELINESS")
print("Orders after 2026-12-31:", (dates > CUTOFF_DATE).sum())

print("\n6. ACCURACY")
valid_amounts = amounts.dropna()
q1 = valid_amounts.quantile(0.25)
q3 = valid_amounts.quantile(0.75)
iqr = q3 - q1
upper_limit = q3 + 1.5 * iqr
outliers = (valid_amounts > upper_limit).sum()

print("IQR upper limit:", round(upper_limit, 2))
print("Potential high-value outliers:", outliers)
print("Decision: Outliers retained because they cannot be confirmed as errors.")


# ============================================================
# 3. PANDAS CLEANING AND MERGE
# ============================================================

print("\n" + "=" * 60)
print("PANDAS CLEANING")
print("=" * 60)

customers, orders, merged, pandas_log, unmatched = clean_pandas(
    customers_raw, orders_raw
)

for step, before, after, reason in pandas_log:
    log_step(step, before, after, reason)
    print(f"{step}: {before} -> {after}")

print("\nCLEANED CUSTOMERS:", customers.shape)
print("CLEANED ORDERS:", orders.shape)
print("UNMATCHED ORDERS:", unmatched)
print("MERGED DATA:", merged.shape)
log_step("Remove unmatched orders", len(orders), len(merged),
         "No matching customer record exists")
merged.to_csv("cleaned_orders.csv", index=False)

cleaning_log_df = pd.DataFrame(cleaning_log)
cleaning_log_df.to_csv("cleaning_log.csv", index=False)


# ============================================================
# 4. PANDAS ANALYTICS
# ============================================================

print("\n" + "=" * 60)
print("PANDAS ANALYTICS")
print("=" * 60)

pivot, median_days, top_result, pandas_revenue = pandas_analytics(merged)

print("\nCITY x MONTH REVENUE PIVOT (COMPLETED ONLY)")
print(pivot)

print("\nMEDIAN DAYS BETWEEN FIRST AND SECOND ORDERS:")
print(median_days)

print("\nMONTH AND CITY WITH MAX REVENUE:")
print(top_result)


# ============================================================
# 5. POLARS LAZY API
# ============================================================

print("\n" + "=" * 60)
print("POLARS LAZY API")
print("=" * 60)

polars_query = build_polars_query()

print("\nPOLARS OPTIMIZED QUERY PLAN")
print(polars_query.explain(optimized=True))

polars_result = polars_query.collect()

print("\nPOLARS CITY x MONTH REVENUE")
print(polars_result)


# ============================================================
# 6. PANDAS VS POLARS VALIDATION
# ============================================================

print("\n" + "=" * 60)
print("PANDAS VS POLARS VALIDATION")
print("=" * 60)

pandas_compare = pandas_revenue.sort_values(
    ["city", "month"]
).reset_index(drop=True)

polars_compare = (
    polars_result.to_pandas()
    .sort_values(["city", "month"])
    .reset_index(drop=True)
)

comparison = pandas_compare.merge(
    polars_compare,
    on=["city", "month"],
    how="outer",
    suffixes=("_pandas", "_polars")
).fillna(0)

if not comparison.empty:
    max_difference = (
        comparison["revenue_pandas"] - comparison["revenue_polars"]
    ).abs().max()
else:
    max_difference = 0

print("Pandas groups:", len(pandas_compare))
print("Polars groups:", len(polars_compare))
print("Maximum revenue difference:", max_difference)
print("Results match:", max_difference < 0.01)


# ============================================================
# 7. PERFORMANCE TEST - 3 RUNS
# ============================================================

print("\n" + "=" * 60)
print("PERFORMANCE TEST")
print("=" * 60)

pandas_times = []
polars_times = []

for run in range(3):
        # Pandas: read + cleaning + merge + city/month revenue
    start = time.perf_counter()

    c = pd.read_json(CUSTOMERS_FILE, lines=True)
    o = pd.read_csv(ORDERS_FILE)
    _, _, merged_test, _, _ = clean_pandas(c, o)
    done = merged_test[merged_test["status"] == "completed"].copy()
    done["month"] = done["order_date"].dt.strftime("%Y-%m")
    done.groupby(["city", "month"], as_index=False)["amount"].sum()

    pandas_times.append(time.perf_counter() - start)
    # Polars: Lazy API query
    start = time.perf_counter()

    build_polars_query().collect()

    polars_times.append(time.perf_counter() - start)


pandas_average = sum(pandas_times) / len(pandas_times)
polars_average = sum(polars_times) / len(polars_times)

print("Pandas times:", pandas_times)
print("Polars times:", polars_times)

print("Pandas average:", round(pandas_average, 4), "seconds")
print("Polars average:", round(polars_average, 4), "seconds")

if polars_average > 0:
    print(
        "Pandas / Polars ratio:",
        round(pandas_average / polars_average, 2)
    )

print("\n" + "=" * 60)
print("PROCESS COMPLETED")
print("=" * 60)
