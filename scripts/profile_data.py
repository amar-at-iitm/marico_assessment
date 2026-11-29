import os
import sqlite3
import zipfile
import xml.etree.ElementTree as ET
import pandas as pd

DATA_DIR = "data"
CSV_DIR = os.path.join(DATA_DIR, "csv")

readme_df = pd.read_csv(os.path.join(CSV_DIR, "README.csv"))
rm = pd.read_csv(os.path.join(CSV_DIR, "Retailer_Master.csv"))
pm = pd.read_csv(os.path.join(CSV_DIR, "Product_Master.csv"))
ph = pd.read_csv(os.path.join(CSV_DIR, "Purchase_History.csv"))
di = pd.read_csv(os.path.join(CSV_DIR, "Distributor_Inventory.csv"))
rp = pd.read_csv(os.path.join(CSV_DIR, "Retailer_Preferences.csv"))
cs = pd.read_csv(os.path.join(CSV_DIR, "Call_Scenarios.csv"))

print("=== AUDIT OF DATASET IMPERFECTIONS & EDGE CASES ===")

# 1. Check language mismatch between Retailer_Master and Retailer_Preferences
merged_r = rm.merge(rp, on="Retailer_ID", suffixes=("_master", "_pref"))
lang_mismatch = merged_r[merged_r["Preferred_Language_master"] != merged_r["Preferred_Language_pref"]]
print(f"1. Language mismatch between Master and Preferences: {len(lang_mismatch)} rows")
if len(lang_mismatch) > 0:
    print(lang_mismatch[["Retailer_ID", "Retailer_Name", "Preferred_Language_master", "Preferred_Language_pref"]])

# 2. Check Do_Not_Call_Flag distribution
print("\n2. Do_Not_Call_Flag counts:")
print(rp["Do_Not_Call_Flag"].value_counts(dropna=False))
dnc_retailers = merged_r[merged_r["Do_Not_Call_Flag"].astype(str).str.lower() == "yes"]
print("Retailers with Do_Not_Call_Flag == Yes:", list(dnc_retailers["Retailer_ID"]))

# 3. Check Preferred Languages, Segments, Outlet Types, Calling Windows, Cross_Sell_Opportunity
print("\n3. Preferred Languages (Master):", rm["Preferred_Language"].value_counts().to_dict())
print("   Retailer Segments:", rm["Retailer_Segment"].value_counts().to_dict())
print("   Outlet Types:", rm["Outlet_Type"].value_counts().to_dict())
print("   Distributors in Retailer_Master:", rm["Distributor_ID"].value_counts().to_dict())
print("   Preferred Calling Windows:", rp["Preferred_Calling_Window"].value_counts().to_dict())
print("   Cross Sell Opportunities:", rp["Cross_Sell_Opportunity"].value_counts().to_dict())

# 4. Check Distributor_Inventory anomalies
print("\n4. Distributor_Inventory Stock_Status counts:")
print(di["Stock_Status"].value_counts(dropna=False))
print("   Distributors in Inventory:", di["Distributor_ID"].value_counts().to_dict())
zero_stock = di[di["Available_Stock_Units"] <= 0]
low_stock = di[(di["Available_Stock_Units"] > 0) & (di["Available_Stock_Units"] <= 20)]
print(f"   Zero stock rows: {len(zero_stock)}, Low stock (1..20) rows: {len(low_stock)}")
print("   Stock status vs Available_Stock_Units min/max:")
print(di.groupby("Stock_Status")["Available_Stock_Units"].agg(["count", "min", "max", "mean"]))

# 5. Check Purchase_History anomalies
print("\n5. Purchase_History checks:")
print(f"   Total rows: {len(ph)}, Unique Retailers in PH: {ph['Retailer_ID'].nunique()}, Unique SKUs in PH: {ph['SKU_ID'].nunique()}")
dup_ph = ph[ph.duplicated(subset=["Retailer_ID", "SKU_ID"], keep=False)]
print(f"   Duplicate (Retailer_ID, SKU_ID) pairs in Purchase_History: {len(dup_ph)} rows ({dup_ph[['Retailer_ID', 'SKU_ID']].drop_duplicates().shape[0]} unique pairs)")
retailers_no_ph = set(rm["Retailer_ID"]) - set(ph["Retailer_ID"])
print(f"   Retailers with NO purchase history: {retailers_no_ph}")
print("   Purchase_History numerical summary:")
print(ph[["Last_Order_Quantity_Units", "Previous_Order_Quantity_Units", "Average_Monthly_Quantity_Units", "Days_Since_Last_Order"]].describe())

# 6. Check if any Purchase_History last order quantity > current available stock for that retailer's distributor
ph_dist = ph.merge(rm[["Retailer_ID", "Distributor_ID"]], on="Retailer_ID").merge(di, on=["Distributor_ID", "SKU_ID"])
stock_conflict = ph_dist[ph_dist["Last_Order_Quantity_Units"] > ph_dist["Available_Stock_Units"]]
print(f"\n6. Historical orders where Last_Order_Quantity_Units > current Available_Stock_Units: {len(stock_conflict)} rows")
if len(stock_conflict) > 0:
    print(stock_conflict[["Retailer_ID", "Distributor_ID", "SKU_ID", "Last_Order_Quantity_Units", "Available_Stock_Units", "Stock_Status"]].head(15))

# 7. Check Preferred_Brands vs actual Purchase_History brands
ph_brands = ph.merge(pm[["SKU_ID", "Brand", "Category"]], on="SKU_ID")
print("\n7. Category distribution in Purchase_History:")
print(ph_brands["Category"].value_counts())
print("   Brand distribution in Purchase_History:")
print(ph_brands["Brand"].value_counts())
