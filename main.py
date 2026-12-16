
import pandas as pd
import polars as pl
import json
import time
import os

SID = 2026201210

customers_file = f"customers_{SID}.jsonl"
orders_file = f"orders_{SID}.csv"

# 1. Datasetləri oxumaq
customers = pd.read_json(customers_file, lines=True)
orders = pd.read_csv(orders_file)

print("CUSTOMERS:", customers.shape)
print("ORDERS:", orders.shape)

print("\nCUSTOMERS INFO")
customers.info()

print("\nORDERS INFO")
orders.info()

print("\nMISSING VALUES")
print("Customers:\n", customers.isna().sum())
print("Orders:\n", orders.isna().sum())

print("\nDUPLICATES")
print("Customers:", customers.duplicated().sum())
print("Orders:", orders.duplicated().sum())

print("\nCITY VALUES")
print(customers["city"].value_counts())

print("\nORDER STATUS")
print(orders["status"].value_counts())

print("\nRANDOM SAMPLE")
print(orders.sample(15, random_state=1))

# 2. Müştərilərin təmizlənməsi
before_customers = len(customers)

customers["city"] = (
    customers["city"]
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

customers = customers.drop_duplicates(subset="customer_id", keep="first")

customers["phone"] = customers["phone"].str.replace(r"\D", "", regex=True)

# 3. Sifarişlərin təmizlənməsi
before_orders = len(orders)

orders = orders.drop_duplicates()
orders["status"] = orders["status"].str.strip().str.lower()

orders["amount"] = pd.to_numeric(orders["amount"], errors="coerce")

orders["order_date"] = pd.to_datetime(
    orders["order_date"],
    format="%d.%m.%Y",
    errors="coerce"
)

orders = orders[
    (orders["amount"].notna()) &
    (orders["amount"] > 0) &
    (orders["order_date"].notna()) &
    (orders["order_date"] <= pd.Timestamp("2026-12-31"))
].copy()

# 4. Müştəri ID-lərinin yoxlanılması
orders["customer_id"] = orders["customer_id"].astype(int)

customers["customer_id"] = customers["customer_id"].astype(int)

merged = orders.merge(
    customers,
    on="customer_id",
    how="left",
    validate="many_to_one",
    indicator=True
)

unmatched = merged[merged["_merge"] == "left_only"]

print("\nUNMATCHED ORDERS:", len(unmatched))

merged = merged[merged["_merge"] == "both"].copy()

# 5. Analitik cədvəllər
completed = merged[merged["status"].str.lower() == "completed"].copy()

completed["month"] = completed["order_date"].dt.to_period("M").astype(str)

pivot = completed.pivot_table(
    index="city",
    columns="month",
    values="amount",
    aggfunc="sum",
    fill_value=0
)

print("\nCITY x MONTH REVENUE")
print(pivot)

order_dates = (
    merged.sort_values("order_date")
    .groupby("customer_id")["order_date"]
    .apply(lambda x: x.iloc[1] - x.iloc[0] if len(x) >= 2 else pd.NaT)
)

days = order_dates.dropna().dt.days

print("\nMEDIAN DAYS BETWEEN FIRST AND SECOND ORDER:", days.median())

print("\nTOP REVENUE MONTH AND CITY")
print(completed.groupby(["month", "city"])["amount"].sum().idxmax())

# 6. Təmizləmə jurnalı
log = pd.DataFrame([
    ["Customer duplicates", before_customers, len(customers),
     before_customers - len(customers), "Duplicate customer IDs"],
    ["Order cleaning", before_orders, len(orders),
     before_orders - len(orders), "Duplicate, invalid and out-of-range orders"],
    ["Unmatched customers", len(merged) + len(unmatched), len(merged),
     len(unmatched), "Orders without matching customer"]
], columns=[
    "addım", "əvvəl_sətir", "sonra_sətir",
    "təsir_edən_sətir", "səbəb"
])

log.to_csv("cleaning_log.csv", index=False, encoding="utf-8-sig")

# 7. Təmiz məlumatları saxlamaq
merged.to_csv("cleaned_orders.csv", index=False, encoding="utf-8-sig")

print("\nCLEANING LOG")
print(log)

print("\nFINAL ROWS:", len(merged))
print("PANDAS CLEANING COMPLETED")
