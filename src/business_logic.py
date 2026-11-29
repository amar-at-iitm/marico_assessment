"""
Explainable Business Logic & Personalisation Engine for Marico AI Telecaller.

Implements 5 transparent, deterministic rules required by Deliverable C:
1. WHEN TO CALL: Pre-call DNC compliance filter, Calling Window check, Urgency Ratio (U_r), and Priority Score.
2. WHAT TO RECOMMEND: SKU Depletion Index (D_i) combined with real-time Distributor Inventory check and in-stock substitute resolution.
3. HOW MUCH TO RECOMMEND: Recommended Order Quantity (ROQ) blending last order quantity and monthly run-rate, capped by Available_Stock_Units.
4. WHEN & WHAT TO CROSS-SELL: Margin-aware, stock-validated 1-item cross-sell/upsell selector triggered only after core replenishment capture.
5. WHEN TO ESCALATE: Deterministic escalation rules for complaints (CS06), human requests (CS10), discount disputes (CS08), and repeated ASR uncertainty (CS18).
"""

import os
import sqlite3
from typing import Dict, List, Any, Optional

DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "marico_gt.db",
)


def get_db_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def get_all_retailers_summary(
    db_path: str = DEFAULT_DB_PATH,
    current_window: str = "15:00-17:00",
) -> List[Dict[str, Any]]:
    """
    Returns all 100 retailers ranked by Call Priority Score, along with DNC status
    and window match flags.
    """
    conn = get_db_connection(db_path)
    query = """
        SELECT
            rm.Retailer_ID,
            rm.Retailer_Name,
            rm.City,
            rm.State,
            rm.Preferred_Language,
            rm.Outlet_Type,
            rm.Retailer_Segment,
            rm.Distributor_ID,
            rm.Synthetic_Contact_ID,
            rm.Estimated_Monthly_Sales_INR,
            rp.Preferred_Calling_Window,
            rp.Preferred_Brands,
            rp.Purchase_Frequency_Days,
            rp.Typical_Order_Value_INR,
            rp.Cross_Sell_Opportunity,
            rp.Do_Not_Call_Flag,
            MAX(ph.Days_Since_Last_Order) AS Max_Days_Since_Last_Order,
            AVG(ph.Days_Since_Last_Order) AS Avg_Days_Since_Last_Order
        FROM Retailer_Master rm
        JOIN Retailer_Preferences rp ON rm.Retailer_ID = rp.Retailer_ID
        LEFT JOIN Purchase_History ph ON rm.Retailer_ID = ph.Retailer_ID
        GROUP BY rm.Retailer_ID
        ORDER BY rm.Retailer_ID
    """
    rows = [dict(r) for r in conn.execute(query).fetchall()]
    conn.close()

    results = []
    for r in rows:
        freq = max(1, int(r["Purchase_Frequency_Days"] or 14))
        max_days = int(r["Max_Days_Since_Last_Order"] or 0)
        sales = float(r["Estimated_Monthly_Sales_INR"] or 0)
        dnc_flag = str(r["Do_Not_Call_Flag"]).strip().lower() == "yes"
        window_match = r["Preferred_Calling_Window"] == current_window

        # Rule 1 Formula: Urgency Ratio U_r = Max_Days_Since_Last_Order / Purchase_Frequency_Days
        urgency_ratio = round(max_days / freq, 2)

        # Priority Score (0 to 100): 60% Replenishment Urgency + 40% Outlet Sales Potential
        norm_urgency = min(1.5, urgency_ratio) / 1.5
        norm_sales = min(1.0, sales / 350000.0)
        priority_score = round(100.0 * (0.60 * norm_urgency + 0.40 * norm_sales), 1)

        r["Urgency_Ratio"] = urgency_ratio
        r["Priority_Score"] = priority_score
        r["DNC_Blocked"] = dnc_flag
        r["Window_Match"] = window_match
        r["Eligible_For_Auto_Call"] = (not dnc_flag) and (urgency_ratio >= 0.85)
        results.append(r)

    return results


def find_in_stock_substitute(
    conn: sqlite3.Connection,
    distributor_id: str,
    target_sku: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """
    Finds the closest in-stock substitute at the same distributor when a requested
    or historical SKU has 0 available stock.
    Priority:
      1. Same Brand AND same Category (e.g., another pack size or variant)
      2. Same Category (e.g., Nihar Coconut Oil if all Parachute Coconut Oil is OOS)
    """
    query = """
        SELECT
            pm.SKU_ID,
            pm.Brand,
            pm.Product_Name,
            pm.Pack_Size,
            pm.Category,
            pm.MRP_INR,
            pm.Distributor_Billing_Price_INR,
            pm.Selling_Unit,
            di.Available_Stock_Units,
            di.Stock_Status
        FROM Product_Master pm
        JOIN Distributor_Inventory di ON pm.SKU_ID = di.SKU_ID
        WHERE di.Distributor_ID = ?
          AND pm.SKU_ID != ?
          AND pm.Category = ?
          AND di.Available_Stock_Units > 0
        ORDER BY
          CASE WHEN pm.Brand = ? THEN 0 ELSE 1 END ASC,
          CASE WHEN pm.Product_Name = ? THEN 0 ELSE 1 END ASC,
          di.Available_Stock_Units DESC
        LIMIT 2
    """
    rows = [
        dict(r)
        for r in conn.execute(
            query,
            (
                distributor_id,
                target_sku["SKU_ID"],
                target_sku["Category"],
                target_sku["Brand"],
                target_sku["Product_Name"],
            ),
        ).fetchall()
    ]
    return rows[0] if rows else None


def build_retailer_call_plan(
    retailer_id: str,
    db_path: str = DEFAULT_DB_PATH,
    current_window: str = "15:00-17:00",
    demo_override_dnc: bool = True,
) -> Dict[str, Any]:
    """
    Computes the complete pre-call intelligence & personalisation plan for a retailer:
      - Retailer profile & preference metadata
      - Rule 1: Call Eligibility, DNC Compliance Status, Urgency Ratio, Priority Score
      - Rule 2 & 3: Historical SKUs ranked by Depletion Index (D_i) with Stock-Capped ROQ (Q_rec)
      - Rule 4: Contextual 1-item Cross-Sell / Upsell recommendation validated against Distributor Inventory
    """
    conn = get_db_connection(db_path)

    # 1. Fetch Retailer Master + Preferences
    ret_row = conn.execute(
        """
        SELECT
            rm.*,
            rp.Preferred_Calling_Window,
            rp.Preferred_Brands,
            rp.Purchase_Frequency_Days,
            rp.Typical_Order_Value_INR,
            rp.Cross_Sell_Opportunity,
            rp.Do_Not_Call_Flag
        FROM Retailer_Master rm
        JOIN Retailer_Preferences rp ON rm.Retailer_ID = rp.Retailer_ID
        WHERE rm.Retailer_ID = ?
        """,
        (retailer_id,),
    ).fetchone()

    if not ret_row:
        conn.close()
        raise ValueError(f"Retailer_ID '{retailer_id}' not found in database.")

    retailer = dict(ret_row)
    distributor_id = retailer["Distributor_ID"]
    preferred_brands = [
        b.strip() for b in str(retailer.get("Preferred_Brands", "")).split(",") if b.strip()
    ]
    freq_days = max(1, int(retailer.get("Purchase_Frequency_Days") or 14))
    dnc_flag = str(retailer.get("Do_Not_Call_Flag", "No")).strip().lower() == "yes"

    # 2. Fetch Purchase History joined with Product Master and Distributor Inventory
    ph_rows = conn.execute(
        """
        SELECT
            ph.Transaction_ID,
            ph.SKU_ID,
            ph.Order_Date,
            ph.Last_Order_Quantity_Units,
            ph.Previous_Order_Quantity_Units,
            ph.Average_Monthly_Quantity_Units,
            ph.Days_Since_Last_Order,
            pm.Brand,
            pm.Product_Name,
            pm.Pack_Size,
            pm.Category,
            pm.MRP_INR,
            pm.Distributor_Billing_Price_INR,
            pm.Selling_Unit,
            pm.MOQ_Units,
            di.Available_Stock_Units,
            di.Stock_Status
        FROM Purchase_History ph
        JOIN Product_Master pm ON ph.SKU_ID = pm.SKU_ID
        JOIN Distributor_Inventory di
          ON ph.SKU_ID = di.SKU_ID AND di.Distributor_ID = ?
        WHERE ph.Retailer_ID = ?
        """,
        (distributor_id, retailer_id),
    ).fetchall()

    history_items = []
    for row in ph_rows:
        item = dict(row)
        last_qty = max(1, int(item["Last_Order_Quantity_Units"]))
        avg_monthly = max(1, int(item["Average_Monthly_Quantity_Units"]))
        days_since = int(item["Days_Since_Last_Order"])
        avail_stock = int(item["Available_Stock_Units"])
        moq = max(1, int(item["MOQ_Units"]))
        billing_price = float(item["Distributor_Billing_Price_INR"])
        mrp_price = float(item["MRP_INR"])

        # Rule 2 Formula: SKU Depletion Index D_i
        # D_i = (Days_Since_Last_Order * (Average_Monthly_Quantity_Units / 30)) / Last_Order_Quantity_Units
        daily_run_rate = avg_monthly / 30.0
        estimated_consumed = days_since * daily_run_rate
        depletion_index = round(estimated_consumed / last_qty, 2)

        # Rule 3 Formula: Recommended Order Quantity (ROQ)
        # Q_raw = round(0.6 * Last_Order_Qty + 0.4 * Avg_Monthly_Qty)
        q_raw = max(moq, int(round(0.60 * last_qty + 0.40 * avg_monthly)))

        substitute = None
        if avail_stock <= 0:
            q_rec = 0
            stock_note = "OUT_OF_STOCK"
            substitute = find_in_stock_substitute(conn, distributor_id, item)
        elif q_raw > avail_stock:
            q_rec = avail_stock
            stock_note = f"CAPPED_AT_AVAILABLE_STOCK ({q_raw} -> {avail_stock})"
        else:
            q_rec = q_raw
            stock_note = "IN_STOCK"

        is_pref_brand = item["Brand"] in preferred_brands
        item.update(
            {
                "Daily_Run_Rate": round(daily_run_rate, 2),
                "Depletion_Index": depletion_index,
                "Is_Overdue": depletion_index >= 0.80 or days_since >= freq_days,
                "Is_Preferred_Brand": is_pref_brand,
                "Target_Unconstrained_Qty": q_raw,
                "Recommended_Qty": q_rec,
                "Recommended_Line_Value_INR": round(q_rec * billing_price, 2),
                "Retailer_Margin_Per_Unit_INR": round(mrp_price - billing_price, 2),
                "Stock_Constraint_Status": stock_note,
                "Suggested_Substitute": substitute,
            }
        )
        history_items.append(item)

    # Sort historical items for recommendation priority:
    # 1. In-stock overdue items from preferred brands with highest Depletion Index
    history_items.sort(
        key=lambda x: (
            1 if x["Available_Stock_Units"] > 0 else 0,
            1 if x["Is_Overdue"] else 0,
            1 if x["Is_Preferred_Brand"] else 0,
            x["Depletion_Index"],
        ),
        reverse=True,
    )

    in_stock_recs = [x for x in history_items if x["Available_Stock_Units"] > 0]
    oos_history_items = [x for x in history_items if x["Available_Stock_Units"] <= 0]
    top_replenishment_skus = in_stock_recs[:3]

    # 3. Rule 1: Call Eligibility & Priority Math
    max_days = max((x["Days_Since_Last_Order"] for x in history_items), default=0)
    urgency_ratio = round(max_days / freq_days, 2)
    sales = float(retailer.get("Estimated_Monthly_Sales_INR") or 0)
    priority_score = round(
        100.0 * (0.60 * (min(1.5, urgency_ratio) / 1.5) + 0.40 * min(1.0, sales / 350000.0)),
        1,
    )

    eligibility = {
        "do_not_call_flag": retailer["Do_Not_Call_Flag"],
        "dnc_blocked_in_production": dnc_flag,
        "demo_override_active": dnc_flag and demo_override_dnc,
        "can_proceed_with_call": (not dnc_flag) or demo_override_dnc,
        "preferred_calling_window": retailer["Preferred_Calling_Window"],
        "current_window_matches": retailer["Preferred_Calling_Window"] == current_window,
        "purchase_frequency_days": freq_days,
        "max_days_since_last_order": max_days,
        "urgency_ratio": urgency_ratio,
        "priority_score": priority_score,
        "dnc_warning_message": (
            f"Retailer {retailer_id} ({retailer['Retailer_Name']}) has Do_Not_Call_Flag = 'Yes' "
            "in Retailer_Preferences. Production auto-dialer blocks this outlet; "
            "Demo Override allows manual test calls."
            if dnc_flag
            else None
        ),
    }

    # 4. Rule 4: Cross-Sell / Upsell Recommendation
    opp_label = str(retailer.get("Cross_Sell_Opportunity", "No clear opportunity")).strip()
    top_rep_sku_ids = {x["SKU_ID"] for x in top_replenishment_skus}
    cross_sell_plan = _select_cross_sell_sku(
        conn, distributor_id, opp_label, top_rep_sku_ids, history_items
    )

    conn.close()

    return {
        "retailer": retailer,
        "eligibility": eligibility,
        "top_replenishment_skus": top_replenishment_skus,
        "out_of_stock_history_skus": oos_history_items,
        "all_purchase_history": history_items,
        "cross_sell_recommendation": cross_sell_plan,
    }


def _select_cross_sell_sku(
    conn: sqlite3.Connection,
    distributor_id: str,
    opportunity_label: str,
    exclude_sku_ids: set,
    history_items: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Deterministic Rule 4 mapping from Retailer_Preferences.Cross_Sell_Opportunity
    to a specific in-stock SKU, trial quantity, and retailer margin pitch.
    """
    candidate_map = {
        "Parachute 200 ml to 500 ml trade-up": {
            "type": "UPSELL_TRADE_UP",
            "candidates": ["P001", "P003"],
            "default_qty": 6,
            "pitch_reason": (
                "Trade-up from Parachute 200 ml (Rs 84) to Parachute 500 ml (Rs 176 billing, Rs 220 MRP) "
                "for higher ₹44/bottle retailer margin and better family-pack retention."
            ),
        },
        "Saffola Gold replenishment": {
            "type": "CROSS_SELL_REPLENISHMENT",
            "candidates": ["P006", "P007", "P008"],
            "default_qty": 6,
            "pitch_reason": (
                "High-velocity heart-healthy edible oil (Saffola Gold) frequently bought alongside "
                "hair/coconut oils with 20% retailer margin."
            ),
        },
        "Livon / Set Wet personal care cross-sell": {
            "type": "CATEGORY_EXPANSION_PERSONAL_CARE",
            "candidates": ["P013", "P014", "P012", "P015"],
            "default_qty": 6,
            "pitch_reason": (
                "Expand personal care assortment with fast-moving youth grooming SKUs "
                "(Livon Serum / Set Wet Gel) offering 20% margin on MRP."
            ),
        },
        "Saffola Oats cross-sell": {
            "type": "CATEGORY_EXPANSION_FOODS",
            "candidates": ["P009", "P011", "P010"],
            "default_qty": 6,
            "pitch_reason": (
                "Expand healthy breakfast Foods assortment with Saffola Oats / Masala Oats."
            ),
        },
    }

    if opportunity_label not in candidate_map:
        return {
            "should_cross_sell": False,
            "opportunity_label": opportunity_label,
            "reason": "Retailer_Preferences indicates 'No clear opportunity'; avoid pushy selling.",
        }

    spec = candidate_map[opportunity_label]
    hist_by_sku = {h["SKU_ID"]: h for h in history_items}

    # Find first candidate that is in stock at this distributor (preferring ones not already in top 3 opening pitch)
    chosen_row = None
    for pass_num in (1, 2):
        for sku_id in spec["candidates"]:
            if pass_num == 1 and sku_id in exclude_sku_ids:
                continue
            row = conn.execute(
                """
                SELECT
                    pm.*,
                    di.Available_Stock_Units,
                    di.Stock_Status
                FROM Product_Master pm
                JOIN Distributor_Inventory di ON pm.SKU_ID = di.SKU_ID
                WHERE di.Distributor_ID = ? AND pm.SKU_ID = ? AND di.Available_Stock_Units > 0
                """,
                (distributor_id, sku_id),
            ).fetchone()
            if row:
                chosen_row = dict(row)
                break
        if chosen_row:
            break

    if not chosen_row:
        return {
            "should_cross_sell": False,
            "opportunity_label": opportunity_label,
            "reason": "Target cross-sell SKUs are currently out of stock at mapped distributor.",
        }

    sku_id = chosen_row["SKU_ID"]
    avail = int(chosen_row["Available_Stock_Units"])
    hist_qty = hist_by_sku[sku_id]["Last_Order_Quantity_Units"] if sku_id in hist_by_sku else spec["default_qty"]
    suggested_qty = min(avail, max(1, int(hist_qty)))
    billing = float(chosen_row["Distributor_Billing_Price_INR"])
    mrp = float(chosen_row["MRP_INR"])

    return {
        "should_cross_sell": True,
        "opportunity_label": opportunity_label,
        "cross_sell_type": spec["type"],
        "sku_id": sku_id,
        "brand": chosen_row["Brand"],
        "product_name": chosen_row["Product_Name"],
        "pack_size": chosen_row["Pack_Size"],
        "selling_unit": chosen_row["Selling_Unit"],
        "distributor_billing_price_inr": billing,
        "mrp_inr": mrp,
        "retailer_margin_per_unit_inr": round(mrp - billing, 2),
        "available_stock_units": avail,
        "suggested_quantity_units": suggested_qty,
        "estimated_incremental_value_inr": round(suggested_qty * billing, 2),
        "pitch_reason": spec["pitch_reason"],
    }
