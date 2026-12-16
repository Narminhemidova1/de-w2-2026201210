import time

import pandas as pd
import polars as pl

STUDENT_ID = "2026201210"
CUTOFF_DATE = pd.Timestamp("2026-12-31")
MAX_AMOUNT = 1000

CUSTOMERS_FILE = f"customers_{STUDENT_ID}.jsonl"
ORDERS_FILE = f"orders_{STUDENT_ID}.csv"

CITY_MAP = {
    "BAKU": "BAKI",
    "GENCE": "GƏNCƏ",
    "GANJA": "GƏNCƏ",
    "SUMGAIT": "SUMQAYIT",
    "LANKARAN": "LƏNKƏRAN",
}

cleaning_log = []


def log_step(step, before, after, reason, affected=None):
    cleaning_log.append({
        "addım": step,
        "əvvəl_sətir": before,
        "sonra_sətir": after,
        "təsir_edən_sətir": before - after if affected is None else affected,
        "səbəb": reason,
    })


def normalize_city(series):
    return series.astype("string").str.strip().str.upper().replace(CITY_MAP)


def count_changed(old, new):
    return int((old.astype("string").fillna("") != new.astype("string").fillna("")).sum())


def clean_pandas(customers_raw, orders_raw):
    log = []
    customers = customers_raw.copy()
    orders = orders_raw.copy()

    def add(step, before, after, reason, affected=None):
        log.append((step, before, after, reason, affected))

    # CUSTOMER CLEANING
    n = len(customers)
    new_city = normalize_city(customers["city"])
    changed = count_changed(customers["city"], new_city)
    customers["city"] = new_city
    add("Normalize customer cities", n, n, "City spelling and formatting standardized", changed)

    customers = customers.drop_duplicates(subset=["customer_id"], keep="first")
    add("Remove duplicate customer IDs", n, len(customers), "One record per customer ID")

    n = len(customers)
    new_phone = (
        customers["phone"].astype("string")
        .str.replace(r"\D", "", regex=True)
        .str.replace(r"^0", "994", regex=True)
    )
    changed = count_changed(customers["phone"], new_phone)
    customers["phone"] = new_phone
    add("Normalize phone numbers", n, n, "Unified format 994XXXXXXXXX", changed)

    # ORDER CLEANING
    n = len(orders)
    orders = orders.drop_duplicates(subset=["order_id"], keep="first").copy()
    add("Remove duplicate orders", n, len(orders), "One record per order ID")

    n = len(orders)
    new_status = orders["status"].astype("string").str.strip().str.lower()
    changed = count_changed(orders["status"], new_status)
    orders["status"] = new_status
    add("Normalize order status", n, n, "Convert status values to lowercase", changed)

    n = len(orders)
    orders["amount"] = pd.to_numeric(orders["amount"], errors="coerce")
    orders = orders.dropna(subset=["amount"])
    add("Remove missing or invalid amounts", n, len(orders), "Amount must be numeric and non-missing")

    n = len(orders)
    orders = orders[orders["amount"] > 0].copy()
    add("Remove non-positive amounts", n, len(orders), "Order amount must be greater than zero")

    n = len(orders)
    orders["order_date"] = pd.to_datetime(orders["order_date"], format="%d.%m.%Y", errors="coerce")
    orders = orders.dropna(subset=["order_date"])
    add("Remove invalid dates", n, len(orders), "Order date must be valid")

    n = len(orders)
    orders = orders[orders["order_date"] <= CUTOFF_DATE]
    add("Remove future dates", n, len(orders), "Exclude dates after 2026-12-31")

    n = len(orders)
    orders = orders[orders["amount"] <= MAX_AMOUNT]
    add("Remove extreme amounts", n, len(orders),
        "Amounts above 1000 treated as entry errors (gap between 1000 and 2000)")

    # MERGE
    merged = orders.merge(
        customers, on="customer_id", how="left",
        validate="many_to_one", indicator=True,
    )
    unmatched = int((merged["_merge"] == "left_only").sum())
    merged = merged[merged["_merge"] == "both"].drop(columns="_merge")

    return customers, orders, merged, log, unmatched


def pandas_revenue_table(merged):
    completed = merged[merged["status"] == "completed"].copy()
    completed["month"] = completed["order_date"].dt.strftime("%Y-%m")
    return (
        completed.groupby(["city", "month"], as_index=False)["amount"]
        .sum()
        .rename(columns={"amount": "revenue"})
    )


def pandas_analytics(merged):
    revenue = pandas_revenue_table(merged)
    pivot = revenue.pivot(index="city", columns="month", values="revenue").fillna(0)

    # 1-ci və 2-ci sifariş (eyni gündə verilənlər də sayılır)
    ordered = merged.sort_values(["customer_id", "order_date", "order_id"])
    rank = ordered.groupby("customer_id").cumcount()
    first = ordered[rank == 0].set_index("customer_id")["order_date"]
    second = ordered[rank == 1].set_index("customer_id")["order_date"]
    median_days = (second - first.loc[second.index]).dt.days.median()

    top = revenue.loc[revenue["revenue"].idxmax()]
    return pivot, median_days, (top["month"], top["city"], round(float(top["revenue"]), 2)), revenue


def build_polars_query():
    customers = (
        pl.scan_ndjson(CUSTOMERS_FILE)
        .with_columns(
            pl.col("city").str.strip_chars().str.to_uppercase().replace(CITY_MAP),
            pl.col("phone").str.replace_all(r"[^0-9]", "").str.replace(r"^0", "994"),
        )
        .unique(subset=["customer_id"], keep="first", maintain_order=True)
    )

    orders = (
        pl.scan_csv(ORDERS_FILE, schema_overrides={"amount": pl.String})
        .unique(subset=["order_id"], keep="first", maintain_order=True)
        .with_columns(
            pl.col("status").str.strip_chars().str.to_lowercase(),
            pl.col("amount").cast(pl.Float64, strict=False),
            pl.col("order_date").str.to_date("%d.%m.%Y", strict=False),
        )
        .filter(
            (pl.col("amount") > 0)
            & (pl.col("amount") <= MAX_AMOUNT)
            & (pl.col("order_date") <= pl.date(2026, 12, 31))
        )
    )

    return (
        orders.join(customers, on="customer_id", how="inner")
        .filter(pl.col("status") == "completed")
        .with_columns(pl.col("order_date").dt.strftime("%Y-%m").alias("month"))
        .group_by(["city", "month"])
        .agg(pl.col("amount").sum().alias("revenue"))
        .sort(["city", "month"])
    )


def section(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


# 1. READ INITIAL DATA
section("INITIAL DATA")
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
print("\nDESCRIBE")
print(orders_raw.describe(include="all"))

# 2. DATA QUALITY CHECKS
section("DATA QUALITY CHECKS")
amounts = pd.to_numeric(orders_raw["amount"], errors="coerce")
dates = pd.to_datetime(orders_raw["order_date"], format="%d.%m.%Y", errors="coerce")
valid_amounts = amounts.dropna()
q1, q3 = valid_amounts.quantile(0.25), valid_amounts.quantile(0.75)
upper_limit = q3 + 1.5 * (q3 - q1)

print("1. COMPLETENESS - missing emails:", customers_raw["email"].isna().sum(),
      "| missing amounts:", orders_raw["amount"].isna().sum())
print("2. UNIQUENESS - duplicate customer IDs:",
      customers_raw.duplicated(subset=["customer_id"]).sum(),
      "| duplicate order rows:", orders_raw.duplicated().sum())
print("3. VALIDITY - invalid/missing amounts:", amounts.isna().sum(),
      "| non-positive:", (amounts <= 0).sum(), "| invalid dates:", dates.isna().sum())
print("4. CONSISTENCY - raw city values:", customers_raw["city"].nunique(),
      "| raw status values:", orders_raw["status"].nunique())
print("5. TIMELINESS - orders after 2026-12-31:", (dates > CUTOFF_DATE).sum())
print("6. ACCURACY - IQR upper limit:", round(upper_limit, 2),
      "| IQR outliers:", (valid_amounts > upper_limit).sum(),
      f"| above {MAX_AMOUNT}:", (valid_amounts > MAX_AMOUNT).sum())
print(f"Decision: amounts above {MAX_AMOUNT} removed as errors; other IQR outliers retained.")

# 3. PANDAS CLEANING AND MERGE
section("PANDAS CLEANING")
customers, orders, merged, pandas_log, unmatched = clean_pandas(customers_raw, orders_raw)

for step, before, after, reason, affected in pandas_log:
    log_step(step, before, after, reason, affected)
    print(f"{step}: {before} -> {after} (affected: {cleaning_log[-1]['təsir_edən_sətir']})")

log_step("Remove unmatched orders", len(orders), len(merged), "No matching customer record exists")

print("\nCLEANED CUSTOMERS:", customers.shape)
print("CLEANED ORDERS:", orders.shape)
print("UNMATCHED ORDERS:", unmatched)
print("MERGED DATA:", merged.shape)

merged.to_csv("cleaned_orders.csv", index=False)
pd.DataFrame(cleaning_log).to_csv("cleaning_log.csv", index=False, encoding="utf-8-sig")

# 4. PANDAS ANALYTICS
section("PANDAS ANALYTICS")
pivot, median_days, top_result, pandas_revenue = pandas_analytics(merged)
print("CITY x MONTH REVENUE PIVOT (COMPLETED ONLY)")
print(pivot.round(2).T.to_string())
print("\nMEDIAN DAYS BETWEEN FIRST AND SECOND ORDERS:", median_days)
print("MONTH, CITY, MAX REVENUE:", top_result)

# 5. POLARS LAZY API
section("POLARS LAZY API")
polars_query = build_polars_query()
print("POLARS OPTIMIZED QUERY PLAN")
print(polars_query.explain(optimized=True))
polars_result = polars_query.collect()
print("\nPOLARS CITY x MONTH REVENUE")
print(polars_result)

# 6. PANDAS VS POLARS VALIDATION
section("PANDAS VS POLARS VALIDATION")
comparison = pandas_revenue.merge(
    polars_result.to_pandas(), on=["city", "month"], how="outer",
    suffixes=("_pandas", "_polars"),
).fillna(0)
max_difference = (comparison["revenue_pandas"] - comparison["revenue_polars"]).abs().max()
print("Pandas groups:", len(pandas_revenue))
print("Polars groups:", polars_result.height)
print("Maximum revenue difference:", max_difference)
print("Results match:", bool(max_difference < 0.01))

# 7. PERFORMANCE TEST - 3 RUNS (read + cleaning + merge + city/month revenue)
section("PERFORMANCE TEST")
pandas_times, polars_times = [], []

for run in range(3):
    start = time.perf_counter()
    c = pd.read_json(CUSTOMERS_FILE, lines=True)
    o = pd.read_csv(ORDERS_FILE)
    merged_test = clean_pandas(c, o)[2]
    pandas_revenue_table(merged_test)
    pandas_times.append(time.perf_counter() - start)

    start = time.perf_counter()
    build_polars_query().collect()
    polars_times.append(time.perf_counter() - start)

pandas_average = sum(pandas_times) / 3
polars_average = sum(polars_times) / 3
print("Pandas times:", [round(t, 4) for t in pandas_times])
print("Polars times:", [round(t, 4) for t in polars_times])
print("Pandas average:", round(pandas_average, 4), "seconds")
print("Polars average:", round(polars_average, 4), "seconds")
print("Pandas / Polars ratio:", round(pandas_average / polars_average, 2))

section("PROCESS COMPLETED")