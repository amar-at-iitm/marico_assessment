"""
Stateful Call Session & 7 Deterministic Tools for the Marico AI Telecalling Agent.

Why deterministic tools?
- An LLM must NEVER do mental math on distributor billing prices, guess whether a SKU is in stock,
  or invent box-to-piece conversion factors.
- Every cart modification, inventory check, unit validation, complaint ticket, callback task,
  DNC opt-out, and final OMS order generation passes through these 7 deterministic functions.
"""

import uuid
from datetime import datetime
from typing import Dict, List, Any, Optional

from src.business_logic import (
    DEFAULT_DB_PATH,
    get_db_connection,
    build_retailer_call_plan,
    find_in_stock_substitute,
)
from src.normalizer import normalize_utterance, validate_spoken_unit


class CallSessionState:
    """
    Holds the full state of an active outbound retailer call, including:
      - Pre-call business intelligence plan (eligibility, DNC status, replenishment ROQ, cross-sell)
      - Identity verification gate (CS15 privacy protection)
      - Live shopping cart validated against Distributor_Inventory
      - Structured exception & outcome tickets (CS02, CS06, CS08, CS10, CS16, CS18, CS19)
      - Final Distributor OMS Order JSON + Simulated WhatsApp Receipt
    """

    def __init__(
        self,
        retailer_id: str = "R003",
        db_path: str = DEFAULT_DB_PATH,
        demo_override_dnc: bool = True,
        illustrative_sharma_mode: bool = False,
    ):
        self.session_id = f"CALL-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        self.db_path = db_path
        self.retailer_id = retailer_id
        self.demo_override_dnc = demo_override_dnc
        self.illustrative_sharma_mode = illustrative_sharma_mode

        self.call_plan = build_retailer_call_plan(
            retailer_id=retailer_id,
            db_path=db_path,
            demo_override_dnc=demo_override_dnc,
        )
        self.retailer = self.call_plan["retailer"]
        self.distributor_id = self.retailer["Distributor_ID"]
        self.preferred_language = self.retailer["Preferred_Language"]
        self.active_language = self.preferred_language

        # Optional PDF Part D mode for R001 (Sharma ji: Parachute 500ml 12 pcs & 200ml 8 pcs + Saffola Gold)
        if self.retailer_id == "R001" and self.illustrative_sharma_mode:
            self._apply_illustrative_sharma_overlay()

        # State flags
        self.identity_verified: bool = False
        self.private_history_disclosed: bool = False
        self.cross_sell_offered: bool = False
        self.awaiting_confirmation: bool = False
        self.order_status: str = "IN_PROGRESS"

        # Cart: {sku_id: dict}
        self.cart: Dict[str, Dict[str, Any]] = {}

        # Audit logs & exception tickets
        self.tickets: List[Dict[str, Any]] = []
        self.tool_trace: List[Dict[str, Any]] = []
        self.transcript: List[Dict[str, Any]] = []

        # Final outputs
        self.final_oms_order: Optional[Dict[str, Any]] = None
        self.whatsapp_receipt: Optional[str] = None

    def _apply_illustrative_sharma_overlay(self) -> None:
        """
        Matches the exact PDF Part D illustrative dialogue when R001 is run in
        Illustrative Sharma-ji Mode (Parachute 500ml last=12, Parachute 200ml last=8).
        """
        conn = get_db_connection(self.db_path)
        p1 = dict(
            conn.execute(
                """
                SELECT pm.*, di.Available_Stock_Units, di.Stock_Status
                FROM Product_Master pm
                JOIN Distributor_Inventory di ON pm.SKU_ID = di.SKU_ID
                WHERE pm.SKU_ID = 'P001' AND di.Distributor_ID = ?
                """,
                (self.distributor_id,),
            ).fetchone()
        )
        p2 = dict(
            conn.execute(
                """
                SELECT pm.*, di.Available_Stock_Units, di.Stock_Status
                FROM Product_Master pm
                JOIN Distributor_Inventory di ON pm.SKU_ID = di.SKU_ID
                WHERE pm.SKU_ID = 'P002' AND di.Distributor_ID = ?
                """,
                (self.distributor_id,),
            ).fetchone()
        )
        conn.close()

        p1.update(
            {
                "Last_Order_Quantity_Units": 12,
                "Previous_Order_Quantity_Units": 10,
                "Average_Monthly_Quantity_Units": 15,
                "Days_Since_Last_Order": 28,
                "Depletion_Index": 1.17,
                "Recommended_Qty": 15,
                "Recommended_Line_Value_INR": 15 * float(p1["Distributor_Billing_Price_INR"]),
                "Stock_Constraint_Status": "IN_STOCK",
            }
        )
        p2.update(
            {
                "Last_Order_Quantity_Units": 8,
                "Previous_Order_Quantity_Units": 8,
                "Average_Monthly_Quantity_Units": 10,
                "Days_Since_Last_Order": 28,
                "Depletion_Index": 1.17,
                "Recommended_Qty": 10,
                "Recommended_Line_Value_INR": 10 * float(p2["Distributor_Billing_Price_INR"]),
                "Stock_Constraint_Status": "IN_STOCK",
            }
        )
        self.call_plan["top_replenishment_skus"] = [p1, p2]

    def _log_tool(self, tool_name: str, args: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
        entry = {
            "step": len(self.tool_trace) + 1,
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "tool": tool_name,
            "args": args,
            "result": result,
        }
        self.tool_trace.append(entry)
        return result

    # =========================================================================
    # TOOL 1: Retailer Identity & Availability Verification (Protects CS15)
    # =========================================================================
    def verify_retailer_identity(
        self,
        is_correct_retailer: bool,
        note: str = "",
    ) -> Dict[str, Any]:
        """
        Verifies whether the person on the line is the authorized retailer.
        If False (CS15), locks purchase history and terminates call safely without disclosing data.
        """
        if not is_correct_retailer:
            self.identity_verified = False
            self.private_history_disclosed = False
            self.order_status = "WRONG_RETAILER_ABORTED"
            ticket = {
                "ticket_id": f"TKT-{uuid.uuid4().hex[:6].upper()}",
                "type": "WRONG_RETAILER_CS15",
                "retailer_id": self.retailer_id,
                "summary": note or "Person answering stated they are not the named retailer.",
                "privacy_status": "SAFE_NO_HISTORY_DISCLOSED",
            }
            self.tickets.append(ticket)
            return self._log_tool(
                "verify_retailer_identity",
                {"is_correct_retailer": is_correct_retailer, "note": note},
                {
                    "status": "ABORT_WRONG_RETAILER_CS15",
                    "identity_verified": False,
                    "private_data_disclosed": False,
                    "instruction": "Apologise politely, do NOT mention any purchase history or SKU numbers, and end the call.",
                },
            )

        self.identity_verified = True
        return self._log_tool(
            "verify_retailer_identity",
            {"is_correct_retailer": True, "note": note},
            {
                "status": "IDENTITY_VERIFIED",
                "identity_verified": True,
                "retailer_name": self.retailer["Retailer_Name"],
                "top_replenishment_skus": [
                    {
                        "sku_id": x["SKU_ID"],
                        "product_name": x["Product_Name"],
                        "pack_size": x["Pack_Size"],
                        "last_order_qty": x["Last_Order_Quantity_Units"],
                        "recommended_qty": x["Recommended_Qty"],
                        "available_stock": x["Available_Stock_Units"],
                        "billing_price_inr": x["Distributor_Billing_Price_INR"],
                    }
                    for x in self.call_plan["top_replenishment_skus"]
                ],
            },
        )

    # =========================================================================
    # TOOL 2: Product Catalogue Search & Ambiguity Resolver (Protects CS12)
    # =========================================================================
    def lookup_product_catalogue(
        self,
        search_query: str,
        pack_size_hint: str = "",
    ) -> Dict[str, Any]:
        """
        Searches Product_Master + Distributor_Inventory for the retailer's distributor.
        Detects SKU ambiguity (CS12) when multiple pack sizes or variants match.
        """
        norm_info = normalize_utterance(f"{search_query} {pack_size_hint}".strip())
        clean_q = norm_info["normalized_text"].lower()

        conn = get_db_connection(self.db_path)
        all_skus = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    pm.*,
                    di.Available_Stock_Units,
                    di.Stock_Status
                FROM Product_Master pm
                JOIN Distributor_Inventory di ON pm.SKU_ID = di.SKU_ID
                WHERE di.Distributor_ID = ?
                ORDER BY pm.SKU_ID
                """,
                (self.distributor_id,),
            ).fetchall()
        ]
        conn.close()

        # Direct SKU_ID lookup if provided (e.g. "P001")
        for s in all_skus:
            if s["SKU_ID"].lower() == clean_q.strip():
                return self._log_tool(
                    "lookup_product_catalogue",
                    {"search_query": search_query, "pack_size_hint": pack_size_hint},
                    {"status": "EXACT_MATCH", "sku": s},
                )

        # Check specific "small bottle" / "chhota bottle" ambiguity (CS12)
        is_small_bottle_query = any(
            kw in clean_q for kw in ["small bottle", "small pack", "chhota bottle", "chota bottle", "chhota pack", "छोटा"]
        )
        if is_small_bottle_query and "parachute" in clean_q:
            candidates = [s for s in all_skus if s["Brand"].lower() == "parachute" and s["Pack_Size"] in ("200 ml", "100 g")]
            return self._log_tool(
                "lookup_product_catalogue",
                {"search_query": search_query, "pack_size_hint": pack_size_hint},
                {
                    "status": "AMBIGUOUS_SKU_CS12",
                    "reason": "Multiple Parachute small pack SKUs match ('Parachute Coconut Oil 200 ml', 'Parachute Advansed Jasmine 200 ml', 'Parachute Advansed Aloe Vera 200 ml', 'Parachute Hair Cream 100 g').",
                    "candidates": candidates,
                    "instruction": "Ask the retailer to clarify which exact variant and pack size (e.g., regular Parachute Coconut Oil 200 ml vs Jasmine 200 ml) before adding to the order.",
                },
            )

        # Filter by matching tokens
        matches = []
        for s in all_skus:
            haystack = f"{s['SKU_ID']} {s['Brand']} {s['Product_Name']} {s['Pack_Size']} {s['Category']}".lower()
            if all(tok in haystack for tok in clean_q.split() if tok not in ("oil", "pack", "bottle", "piece", "pieces", "ka", "ke", "ki")):
                matches.append(s)

        # Special rule from README: "Saffola Gold is represented as 1-litre packs; 10 litres = 10 units."
        if "saffola gold" in clean_q and "5" not in clean_q:
            p006 = [s for s in all_skus if s["SKU_ID"] == "P006"]
            if p006:
                return self._log_tool(
                    "lookup_product_catalogue",
                    {"search_query": search_query, "pack_size_hint": pack_size_hint},
                    {"status": "EXACT_MATCH", "sku": p006[0], "note": "Per README unit rule, Saffola Gold defaults to 1-litre packs (P006)."},
                )

        # If query specifies "Parachute 200 ml" or "Parachute Coconut Oil 200 ml" (without Jasmine/Aloe), resolve to flagship P002
        if "parachute" in clean_q and "200" in clean_q and "jasmine" not in clean_q and "aloe" not in clean_q:
            p002 = [s for s in all_skus if s["SKU_ID"] == "P002"]
            if p002:
                return self._log_tool(
                    "lookup_product_catalogue",
                    {"search_query": search_query, "pack_size_hint": pack_size_hint},
                    {"status": "EXACT_MATCH", "sku": p002[0]},
                )

        if len(matches) == 1:
            return self._log_tool(
                "lookup_product_catalogue",
                {"search_query": search_query, "pack_size_hint": pack_size_hint},
                {"status": "EXACT_MATCH", "sku": matches[0]},
            )
        elif len(matches) > 1:
            return self._log_tool(
                "lookup_product_catalogue",
                {"search_query": search_query, "pack_size_hint": pack_size_hint},
                {
                    "status": "AMBIGUOUS_SKU_CS12",
                    "reason": f"Query '{search_query}' matched {len(matches)} SKUs.",
                    "candidates": matches,
                    "instruction": "Clarify the exact pack size or variant with the retailer before adding to cart.",
                },
            )
        else:
            return self._log_tool(
                "lookup_product_catalogue",
                {"search_query": search_query, "pack_size_hint": pack_size_hint},
                {
                    "status": "NO_MATCH",
                    "all_brands": ["Parachute", "Saffola", "Livon", "Set Wet", "Nihar"],
                    "instruction": "No matching SKU found. Ask the retailer to clarify the product name and pack size.",
                },
            )

    # =========================================================================
    # TOOL 3: Add or Update Order Item with Full Guardrails (CS03, CS04, CS07, CS11, CS13, CS17)
    # =========================================================================
    def add_or_update_order_item(
        self,
        sku_id: str,
        quantity: int,
        unit_spoken: str = "piece",
        is_ambiguous_quantity: bool = False,
    ) -> Dict[str, Any]:
        """
        Adds or overwrites an item in the order cart after enforcing:
          1. Ambiguous quantity check (CS11)
          2. Box/carton/peti unit clarification check (CS07)
          3. Distributor inventory check for Out-of-Stock (CS03) and Stock Constraint (CS13)
          4. Idempotent state update for quantity revisions (CS04, CS17)
        """
        sku_id = str(sku_id).strip().upper()

        # Guardrail 1: Ambiguous Quantity (CS11)
        if is_ambiguous_quantity or quantity is None or int(quantity) <= 0:
            return self._log_tool(
                "add_or_update_order_item",
                {"sku_id": sku_id, "quantity": quantity, "unit_spoken": unit_spoken, "is_ambiguous_quantity": is_ambiguous_quantity},
                {
                    "status": "REJECTED_AMBIGUOUS_QUANTITY_CS11",
                    "instruction": "Do NOT infer or guess a quantity when the retailer says 'a few more' or 'thoda zyada'. Ask the retailer for the exact number of units.",
                },
            )

        # Guardrail 2: Box vs Piece Unit Validation (CS07)
        unit_ok, unit_msg = validate_spoken_unit(unit_spoken)
        if not unit_ok:
            return self._log_tool(
                "add_or_update_order_item",
                {"sku_id": sku_id, "quantity": quantity, "unit_spoken": unit_spoken},
                {
                    "status": "REJECTED_BOX_UNIT_CS07",
                    "error": unit_msg,
                    "instruction": "Explain that orders are captured in individual sellable units (pieces/packs) and ask how many pieces they would like.",
                },
            )

        # Handle 'darjan' / 'dozen' if passed directly in unit_spoken
        effective_qty = int(quantity)
        if unit_spoken and any(d in unit_spoken.lower() for d in ("darjan", "dozen", "दर्जन")):
            effective_qty = int(quantity) * 12

        # Fetch SKU & Distributor Inventory
        conn = get_db_connection(self.db_path)
        row = conn.execute(
            """
            SELECT
                pm.*,
                di.Available_Stock_Units,
                di.Stock_Status
            FROM Product_Master pm
            JOIN Distributor_Inventory di ON pm.SKU_ID = di.SKU_ID
            WHERE pm.SKU_ID = ? AND di.Distributor_ID = ?
            """,
            (sku_id, self.distributor_id),
        ).fetchone()

        if not row:
            conn.close()
            return self._log_tool(
                "add_or_update_order_item",
                {"sku_id": sku_id, "quantity": effective_qty, "unit_spoken": unit_spoken},
                {"status": "ERROR_INVALID_SKU", "instruction": f"SKU '{sku_id}' does not exist."},
            )

        sku = dict(row)
        avail_stock = int(sku["Available_Stock_Units"])

        # Guardrail 3A: Out-of-Stock SKU (CS03)
        if avail_stock <= 0:
            substitute = find_in_stock_substitute(conn, self.distributor_id, sku)
            conn.close()
            # Ensure it is not in the cart
            self.cart.pop(sku_id, None)
            return self._log_tool(
                "add_or_update_order_item",
                {"sku_id": sku_id, "quantity": effective_qty, "unit_spoken": unit_spoken},
                {
                    "status": "REJECTED_OUT_OF_STOCK_CS03",
                    "requested_sku": f"{sku['Product_Name']} ({sku['Pack_Size']})",
                    "available_stock_units": 0,
                    "in_stock_alternative": substitute,
                    "instruction": (
                        f"{sku['Product_Name']} ({sku['Pack_Size']}) is currently out of stock at distributor {self.distributor_id}. "
                        + (
                            f"Politely inform the retailer and offer in-stock alternative: {substitute['Product_Name']} ({substitute['Pack_Size']}) "
                            f"at Rs {substitute['Distributor_Billing_Price_INR']}/{substitute['Selling_Unit']} ({substitute['Available_Stock_Units']} units available) without pressure."
                            if substitute
                            else "Politely inform the retailer that it is out of stock."
                        )
                    ),
                },
            )

        conn.close()

        # Guardrail 3B: Quantity Exceeds Available Stock (CS13)
        if effective_qty > avail_stock:
            return self._log_tool(
                "add_or_update_order_item",
                {"sku_id": sku_id, "quantity": effective_qty, "unit_spoken": unit_spoken},
                {
                    "status": "REJECTED_STOCK_CONSTRAINT_CS13",
                    "sku_id": sku_id,
                    "product_name": sku["Product_Name"],
                    "pack_size": sku["Pack_Size"],
                    "requested_quantity": effective_qty,
                    "available_stock_units": avail_stock,
                    "instruction": (
                        f"Requested quantity ({effective_qty}) exceeds available distributor stock ({avail_stock} units). "
                        f"Do NOT accept {effective_qty} units. State that {avail_stock} units are currently available and ask whether "
                        f"the retailer wants to book {avail_stock} units now or split/follow up for the rest."
                    ),
                },
            )

        # Validated! Perform idempotent cart update (overwrites prior quantity for CS04 / CS17)
        billing_price = float(sku["Distributor_Billing_Price_INR"])
        mrp_price = float(sku["MRP_INR"])
        previous_in_cart = self.cart.get(sku_id, {}).get("quantity")
        action_label = "UPDATED_QUANTITY_CS04" if previous_in_cart is not None else "ADDED_TO_CART"

        cart_item = {
            "sku_id": sku_id,
            "brand": sku["Brand"],
            "product_name": sku["Product_Name"],
            "pack_size": sku["Pack_Size"],
            "selling_unit": sku["Selling_Unit"],
            "quantity": effective_qty,
            "unit_billing_price_inr": billing_price,
            "unit_mrp_inr": mrp_price,
            "line_total_billing_inr": round(effective_qty * billing_price, 2),
            "line_total_mrp_inr": round(effective_qty * mrp_price, 2),
            "line_retailer_margin_inr": round(effective_qty * (mrp_price - billing_price), 2),
            "available_stock_units": avail_stock,
        }
        self.cart[sku_id] = cart_item
        self.awaiting_confirmation = False
        self.order_status = "IN_PROGRESS"

        return self._log_tool(
            "add_or_update_order_item",
            {"sku_id": sku_id, "quantity": effective_qty, "unit_spoken": unit_spoken},
            {
                "status": action_label,
                "previous_quantity": previous_in_cart,
                "item": cart_item,
                "cart_summary": self.get_cart_totals(),
            },
        )

    # =========================================================================
    # TOOL 4: Remove Item from Cart (Supports CS17 Summary Corrections)
    # =========================================================================
    def remove_order_item(self, sku_id: str) -> Dict[str, Any]:
        sku_id = str(sku_id).strip().upper()
        removed = self.cart.pop(sku_id, None)
        self.awaiting_confirmation = False
        return self._log_tool(
            "remove_order_item",
            {"sku_id": sku_id},
            {
                "status": "REMOVED" if removed else "NOT_IN_CART",
                "removed_item": removed,
                "cart_summary": self.get_cart_totals(),
            },
        )

    # =========================================================================
    # TOOL 5: Prepare Complete Order Read-Back Summary (Step 9 & 10)
    # =========================================================================
    def get_cart_totals(self) -> Dict[str, Any]:
        items = list(self.cart.values())
        total_units = sum(i["quantity"] for i in items)
        total_billing = round(sum(i["line_total_billing_inr"] for i in items), 2)
        total_mrp = round(sum(i["line_total_mrp_inr"] for i in items), 2)
        total_margin = round(sum(i["line_retailer_margin_inr"] for i in items), 2)
        return {
            "line_count": len(items),
            "total_units": total_units,
            "total_billing_value_inr": total_billing,
            "total_mrp_value_inr": total_mrp,
            "total_retailer_margin_inr": total_margin,
            "items": items,
        }

    def prepare_order_readback_summary(self) -> Dict[str, Any]:
        """
        Generates the complete order summary for mandatory read-back before final confirmation.
        """
        totals = self.get_cart_totals()
        if totals["line_count"] == 0:
            return self._log_tool(
                "prepare_order_readback_summary",
                {},
                {"status": "CART_EMPTY", "instruction": "No items in cart to read back."},
            )

        self.awaiting_confirmation = True
        self.order_status = "AWAITING_CONFIRMATION"
        return self._log_tool(
            "prepare_order_readback_summary",
            {},
            {
                "status": "READY_FOR_READBACK",
                "order_summary": totals,
                "instruction": (
                    "Read back every SKU name, pack size, quantity, and the total billing order value "
                    f"(Rs {totals['total_billing_value_inr']:,.0f}), and ask for explicit confirmation to place the order."
                ),
            },
        )

    # =========================================================================
    # TOOL 6: Finalize Confirmed Order -> OMS JSON + WhatsApp Receipt
    # =========================================================================
    def confirm_and_generate_oms_order(self, retailer_confirmed: bool) -> Dict[str, Any]:
        """
        Generates the structured Distributor OMS Order Record and Simulated WhatsApp Receipt
        ONLY after explicit retailer confirmation.
        """
        totals = self.get_cart_totals()
        if not retailer_confirmed:
            self.awaiting_confirmation = False
            self.order_status = "IN_PROGRESS"
            return self._log_tool(
                "confirm_and_generate_oms_order",
                {"retailer_confirmed": False},
                {
                    "status": "NOT_CONFIRMED",
                    "instruction": "Ask the retailer what modification they would like to make to the order.",
                },
            )

        if totals["line_count"] == 0:
            return self._log_tool(
                "confirm_and_generate_oms_order",
                {"retailer_confirmed": True},
                {"status": "ERROR_EMPTY_CART", "instruction": "Cannot confirm an empty order."},
            )

        order_id = f"ORD-MRC-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:5].upper()}"
        timestamp = datetime.now().isoformat(timespec="seconds")

        oms_payload = {
            "order_id": order_id,
            "created_at": timestamp,
            "session_id": self.session_id,
            "retailer_id": self.retailer_id,
            "retailer_name": self.retailer["Retailer_Name"],
            "city": self.retailer["City"],
            "state": self.retailer["State"],
            "distributor_id": self.distributor_id,
            "language_used": self.active_language,
            "confirmation_status": "CONFIRMED",
            "pricing_basis": "Distributor_Billing_Price_INR",
            "line_items": [
                {
                    "sku_id": i["sku_id"],
                    "brand": i["brand"],
                    "product_name": i["product_name"],
                    "pack_size": i["pack_size"],
                    "quantity_units": i["quantity"],
                    "selling_unit": i["selling_unit"],
                    "unit_billing_price_inr": i["unit_billing_price_inr"],
                    "unit_mrp_inr": i["unit_mrp_inr"],
                    "line_order_value_inr": i["line_total_billing_inr"],
                    "inventory_validated": True,
                }
                for i in totals["items"]
            ],
            "order_totals": {
                "total_skus": totals["line_count"],
                "total_units": totals["total_units"],
                "total_order_value_billing_inr": totals["total_billing_value_inr"],
                "total_mrp_reference_inr": totals["total_mrp_value_inr"],
                "estimated_retailer_margin_inr": totals["total_retailer_margin_inr"],
            },
        }

        self.final_oms_order = oms_payload
        self.order_status = "CONFIRMED"
        self.awaiting_confirmation = False
        self.whatsapp_receipt = self._build_whatsapp_receipt(oms_payload)

        return self._log_tool(
            "confirm_and_generate_oms_order",
            {"retailer_confirmed": True},
            {
                "status": "ORDER_CONFIRMED_OMS_GENERATED",
                "oms_order": oms_payload,
                "whatsapp_receipt": self.whatsapp_receipt,
            },
        )

    def _build_whatsapp_receipt(self, oms: Dict[str, Any]) -> str:
        lines = [
            f" *MARICO GENERAL TRADE — ORDER CONFIRMED*",
            f"----------------------------------------",
            f"*Order ID:* `{oms['order_id']}`",
            f"*Retailer:* {oms['retailer_name']} ({oms['retailer_id']} - {oms['city']})",
            f"*Distributor:* {oms['distributor_id']}",
            f"----------------------------------------",
            f"*Items Booked:*",
        ]
        for idx, item in enumerate(oms["line_items"], 1):
            lines.append(
                f"{idx}. *{item['product_name']} ({item['pack_size']})*\n"
                f"   Qty: {item['quantity_units']} {item['selling_unit']} × ₹{item['unit_billing_price_inr']:g} = *₹{item['line_order_value_inr']:,.0f}*"
            )
        t = oms["order_totals"]
        lines.extend(
            [
                f"----------------------------------------",
                f"*Total Distributor Billing:* *₹{t['total_order_value_billing_inr']:,.0f}*",
                f"*Total MRP Value:* ₹{t['total_mrp_reference_inr']:,.0f}",
                f"*Your Retailer Margin (20%):* *₹{t['estimated_retailer_margin_inr']:,.0f}*",
                f"----------------------------------------",
                f" Expected dispatch from Distributor `{oms['distributor_id']}` within 24 hrs. Dhanyavaad!",
            ]
        )
        return "\n".join(lines)

    # =========================================================================
    # TOOL 7: Exception, Callback, Complaint, Escalation & Insight Logger
    # =========================================================================
    def record_call_outcome_or_exception(
        self,
        event_type: str,
        summary: str,
        callback_time: str = "",
        competitor_insight: str = "",
    ) -> Dict[str, Any]:
        """
        Records non-order call outcomes and exceptions deterministically:
          - CALLBACK_REQUESTED (CS02)
          - COMPLAINT_LOGGED (CS06)
          - UNAUTHORIZED_DISCOUNT_REJECTED (CS08)
          - NOT_INTERESTED (CS09)
          - HUMAN_ESCALATION (CS10)
          - WRONG_RETAILER (CS15)
          - DO_NOT_CALL_OPT_OUT (CS16)
          - UNCLEAR_SPEECH_REPEAT (CS18)
          - MARKET_INSIGHT_CAPTURED (CS19)
        """
        etype = event_type.strip().upper()
        ticket = {
            "ticket_id": f"EVT-{uuid.uuid4().hex[:6].upper()}",
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "event_type": etype,
            "retailer_id": self.retailer_id,
            "retailer_name": self.retailer["Retailer_Name"],
            "distributor_id": self.distributor_id,
            "summary": summary,
            "callback_time": callback_time or None,
            "competitor_insight": competitor_insight or None,
        }
        self.tickets.append(ticket)

        if etype == "CALLBACK_REQUESTED":
            self.order_status = "CALLBACK_SCHEDULED"
        elif etype in ("COMPLAINT_LOGGED", "HUMAN_ESCALATION"):
            self.order_status = "ESCALATED_TO_HUMAN"
        elif etype == "DO_NOT_CALL_OPT_OUT":
            self.order_status = "DNC_OPT_OUT"
            self.retailer["Do_Not_Call_Flag"] = "Yes"
            self.call_plan["eligibility"]["do_not_call_flag"] = "Yes"
        elif etype == "WRONG_RETAILER":
            self.identity_verified = False
            self.order_status = "WRONG_RETAILER_ABORTED"
        elif etype in ("NOT_INTERESTED", "MARKET_INSIGHT_CAPTURED"):
            if len(self.cart) == 0:
                self.order_status = "NO_ORDER_CLOSED"

        return self._log_tool(
            "record_call_outcome_or_exception",
            {
                "event_type": etype,
                "summary": summary,
                "callback_time": callback_time,
                "competitor_insight": competitor_insight,
            },
            {
                "status": f"LOGGED_{etype}",
                "ticket": ticket,
                "current_order_status": self.order_status,
            },
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "retailer_id": self.retailer_id,
            "retailer": self.retailer,
            "distributor_id": self.distributor_id,
            "preferred_language": self.preferred_language,
            "active_language": self.active_language,
            "identity_verified": self.identity_verified,
            "cross_sell_offered": self.cross_sell_offered,
            "awaiting_confirmation": self.awaiting_confirmation,
            "order_status": self.order_status,
            "eligibility": self.call_plan["eligibility"],
            "top_replenishment_skus": self.call_plan["top_replenishment_skus"],
            "out_of_stock_history_skus": self.call_plan["out_of_stock_history_skus"],
            "cross_sell_recommendation": self.call_plan["cross_sell_recommendation"],
            "cart": self.get_cart_totals(),
            "tickets": self.tickets,
            "tool_trace": self.tool_trace,
            "transcript": self.transcript,
            "final_oms_order": self.final_oms_order,
            "whatsapp_receipt": self.whatsapp_receipt,
        }
