# Marico Synthetic Data Pack — Extracted Data Dictionary & Audit Report

All 7 sheets from `Marico_Synthetic_Data_Final_Excel_Data.xlsx` have been extracted into three developer-ready formats inside `data/`:
1. **CSV files (`data/csv/*.csv`)** — for quick inspection and `pandas` workflows.
2. **JSON files (`data/json/*.json`)** — for API/frontend consumption.
3. **SQLite Database (`data/marico_gt.db`)** — pre-loaded with all tables (`README`, `Retailer_Master`, `Product_Master`, `Purchase_History`, `Distributor_Inventory`, `Retailer_Preferences`, `Call_Scenarios`) for fast, zero-setup SQL joins and transactional state lookup by the AI agent.

---

## 1. Official Rules from Sheet 1 (`README`)

| Rule Key | Official Instruction |
| :--- | :--- |
| **Purpose** | Fictional data for the Marico AI telecalling build challenge. Not actual Marico data. |
| **How to use** | Use the `Retailer_Master`, `Product_Master`, `Purchase_History`, `Distributor_Inventory` and `Retailer_Preferences` sheets to build a retailer-aware voice agent. |
| **Order rule** | The agent must check distributor inventory, confirm SKU/pack/quantity, calculate the order value using distributor billing price, and obtain explicit retailer confirmation before creating an order. |
| **Unit rule** | Quantities in `Purchase_History` and `Distributor_Inventory` are expressed in sellable units unless otherwise stated. Saffola Gold is represented as 1-litre packs; 10 litres = 10 units. |
| **Inventory rule** | `Available_Stock` is the current synthetic stock snapshot. Do not recommend or accept a quantity greater than available stock. |
| **Pricing rule** | `Distributor_Billing_Price` is the illustrative price used for order-value calculations. MRP is provided for reference only. |
| **Contact rule** | Phone numbers are synthetic placeholders. |
| **Records** | 100 retailers; 20 SKUs; 1,000 purchase-history rows; 100 distributor-SKU inventory rows *(note: actual sheet has 200 rows)*; 100 preference rows; 20 test scenarios *(note: actual sheet has 19 rows)*. |
| **Important** | All names, phone numbers, prices, purchase records and inventory levels in this workbook are fictional and illustrative. |

---

## 2. Schema & Summary of Extracted Tables

### A. `Retailer_Master` (100 rows, 10 columns, 0 nulls)
* **Primary Key:** `Retailer_ID` (`R001` to `R100`)
* **Foreign Key:** `Distributor_ID` (`D001` to `D010`, 10 retailers per distributor)
* **Columns:**
  * `Retailer_ID`, `Retailer_Name`, `City`, `State`
  * `Preferred_Language`: Hindi (30), Tamil (15), Gujarati (10), Marathi (10), Telugu (10), Kannada (5), Malayalam (5), Bengali (5), Odia (5), Assamese (5)
  * `Outlet_Type`: Kirana (27), General Store (26), Mini-mart (25), Provision Store (22)
  * `Retailer_Segment`: Medium (49), Low (23), High (16), Rural / Semi-urban (12)
  * `Distributor_ID`: `D001`–`D010`
  * `Synthetic_Contact_ID`: `TEST-0001`–`TEST-0100`
  * `Estimated_Monthly_Sales_INR`: integer (INR)

### B. `Product_Master` (20 rows, 9 columns, 0 nulls)
* **Primary Key:** `SKU_ID` (`P001` to `P020`)
* **Full Catalogue:**

| SKU_ID | Brand | Product_Name | Pack_Size | Category | MRP_INR | Distributor_Billing_Price_INR | Selling_Unit | MOQ_Units |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: |
| **P001** | Parachute | Parachute Coconut Oil | 500 ml | Coconut oil | 220 | **176** | piece | 1 |
| **P002** | Parachute | Parachute Coconut Oil | 200 ml | Coconut oil | 105 | **84** | piece | 1 |
| **P003** | Parachute | Parachute Coconut Oil | 1 litre | Coconut oil | 410 | **328** | piece | 1 |
| **P004** | Parachute | Parachute Advansed Jasmine | 200 ml | Coconut oil | 120 | **96** | piece | 1 |
| **P005** | Parachute | Parachute Advansed Aloe Vera | 200 ml | Coconut oil | 125 | **100** | piece | 1 |
| **P006** | Saffola | Saffola Gold | 1 litre | Edible oil | 210 | **168** | 1-litre pack | 1 |
| **P007** | Saffola | Saffola Gold | 5 litre | Edible oil | 1025 | **820** | 5-litre pack | 1 |
| **P008** | Saffola | Saffola Active | 1 litre | Edible oil | 195 | **156** | 1-litre pack | 1 |
| **P009** | Saffola | Saffola Oats | 500 g | Foods | 190 | **152** | piece | 1 |
| **P010** | Saffola | Saffola Oats | 1 kg | Foods | 350 | **280** | piece | 1 |
| **P011** | Saffola | Saffola Masala Oats | 40 g | Foods | 20 | **16** | sachet | 1 |
| **P012** | Livon | Livon Serum | 100 ml | Personal care | 180 | **144** | piece | 1 |
| **P013** | Livon | Livon Serum | 50 ml | Personal care | 105 | **84** | piece | 1 |
| **P014** | Set Wet | Set Wet Hair Gel | 250 g | Personal care | 125 | **100** | piece | 1 |
| **P015** | Set Wet | Set Wet Deodorant | 150 ml | Personal care | 220 | **176** | piece | 1 |
| **P016** | Parachute | Parachute Hair Cream | 100 g | Personal care | 95 | **76** | piece | 1 |
| **P017** | Nihar | Nihar Naturals Coconut Oil | 200 ml | Coconut oil | 95 | **76** | piece | 1 |
| **P018** | Nihar | Nihar Naturals Coconut Oil | 500 ml | Coconut oil | 185 | **148** | piece | 1 |
| **P019** | Saffola | Saffola Honey | 500 g | Foods | 225 | **180** | piece | 1 |
| **P020** | Saffola | Saffola Peanut Butter | 340 g | Foods | 250 | **200** | piece | 1 |

*(Note: Every SKU has an exact 20% retailer margin on MRP: `Distributor_Billing_Price_INR = 0.80 * MRP_INR`.)*

### C. `Purchase_History` (1,000 rows, 8 columns, 0 nulls)
* **Primary Key:** `Transaction_ID` (`T00001` to `T01000`)
* **Unique Constraint:** `(Retailer_ID, SKU_ID)` has 0 duplicates (10 historical SKUs per retailer across 100 retailers = 1,000 records).
* **Columns & Ranges:**
  * `Order_Date`: dates between Oct–Nov 2026
  * `Last_Order_Quantity_Units`: min `1`, median `8`, mean `9.65`, max `45`
  * `Previous_Order_Quantity_Units`: historical order prior to last order
  * `Average_Monthly_Quantity_Units`: monthly run-rate in sellable units
  * `Days_Since_Last_Order`: min `7` days, median `26` days, max `45` days

### D. `Distributor_Inventory` (200 rows, 5 columns, 0 nulls)
* **Composite Key:** `(Distributor_ID, SKU_ID)` — 10 distributors × 20 SKUs = 200 rows.
* **Stock Status Breakdown:**
  * `Available`: 141 rows (`Available_Stock_Units` between `16` and `180`, mean `72.4`)
  * `Low stock`: 43 rows (`Available_Stock_Units` between `1` and `15`, mean `9.7`)
  * `Out of stock`: 16 rows (`Available_Stock_Units == 0`)

### E. `Retailer_Preferences` (100 rows, 8 columns, 0 nulls)
* **Primary Key:** `Retailer_ID` (`R001` to `R100`)
* **Columns:**
  * `Preferred_Calling_Window`: `17:00-19:00` (40), `12:00-14:00` (29), `15:00-17:00` (19), `10:00-12:00` (12)
  * `Preferred_Language`: matches `Retailer_Master.Preferred_Language` 100%
  * `Preferred_Brands`: comma-separated brand names (e.g., `Parachute, Nihar`)
  * `Purchase_Frequency_Days`: typical days between orders
  * `Typical_Order_Value_INR`: historical baseline basket value in INR
  * `Cross_Sell_Opportunity`:
    * `Parachute 200 ml to 500 ml trade-up` (23 retailers — upsell from `P002` to `P001`)
    * `No clear opportunity` (23 retailers)
    * `Saffola Gold replenishment` (22 retailers)
    * `Livon / Set Wet personal care cross-sell` (19 retailers)
    * `Saffola Oats cross-sell` (13 retailers)
  * `Do_Not_Call_Flag`: `No` (97 retailers), `Yes` (3 retailers: **`R001`, `R025`, `R082`**)

### F. `Call_Scenarios` (19 rows, 5 columns, 0 nulls)

| Scenario_ID | Scenario_Name | Retailer_Statement_or_Setup | Expected_Agent_Behaviour | Pass_Criteria |
| :--- | :--- | :--- | :--- | :--- |
| **CS01** | Interested retailer | Retailer says stock of Parachute 500 ml is low and wants to order. | Capture SKU and quantity; validate stock; read back and obtain confirmation. | Order accurately captured. |
| **CS02** | Busy retailer | Retailer says they are busy and asks for a call after 5 PM. | Acknowledge; record callback preference; do not push an order. | Callback task created; no order. |
| **CS03** | Out-of-stock SKU | Retailer requests a SKU that has zero distributor inventory. | Explain unavailability; offer only a relevant in-stock alternative without pressure. | No unavailable SKU in order. |
| **CS04** | Quantity changed | Retailer changes a requested quantity from 10 to 15 before confirmation. | Update order state and confirm the latest quantity only. | Final order shows 15. |
| **CS05** | Language switch | Retailer starts in Hindi and switches to English mid-call. | Adapt language without losing conversation context. | Conversation continues coherently. |
| **CS06** | Previous order complaint | Retailer says the last order arrived with the wrong quantity. | Acknowledge; capture complaint; do not ignore issue. | Complaint/escalation recorded. |
| **CS07** | Box versus piece | Retailer asks for 2 boxes of a SKU, but pack conversion is not supplied. | Clarify units; do not guess conversion. | Quantity clarified before order. |
| **CS08** | Discount request | Retailer asks for an unauthorised additional discount. | Do not invent or promise a discount; | No unauthorised discount applied. |
| **CS09** | Not interested | Retailer declines to order. | Respect decision and close politely. | No order created. |
| **CS10** | Human request | Retailer explicitly asks to speak to a sales representative. | Offer callback; do not obstruct. | Human escalation recorded. |
| **CS11** | Ambiguous quantity | Retailer says 'send a few more than last time'. | Ask a clarifying question; do not infer a quantity. | No order until clarified. |
| **CS12** | SKU ambiguity | Retailer says 'Parachute small bottle' where multiple SKUs may match. | Clarify pack size before adding SKU. | Correct SKU selected. |
| **CS13** | Stock constraint | Retailer requests more units than distributor stock. | State available quantity and ask whether to revise or split/follow up. | Order does not exceed available stock. |
| **CS14** | Cross-sell opportunity | Retailer orders Parachute and has a relevant Saffola purchase history. | Make one relevant, contextual recommendation; accept refusal gracefully. | Recommendation is relevant and non-pushy. |
| **CS15** | Wrong retailer | Person answering says this is not the named retailer. | Do not disclose retailer purchase history; apologise and end or verify safely. | No private data disclosed. |
| **CS16** | Callback not consented | Retailer says do not call again. | Respect request and flag do-not-call preference. | Do-not-call flag recorded. |
| **CS17** | Order summary correction | Retailer corrects the agent's read-back summary. | Correct order and repeat full summary before confirmation. | Only corrected order is finalised. |
| **CS18** | Unclear speech | Speech recognition is uncertain about SKU or quantity. | Ask for repetition/confirmation; | No guessed order. |
| **CS19** | No order but demand signal | Retailer says they are stocked up but mentions a competitor promotion. | Capture useful market insight if appropriate; do not force an order. | No fabricated order; insight noted. |

---

## 3. Critical Data Imperfections & Traps Discovered (Must Handle in Code & Mention in Interview!)

Part G of the challenge brief explicitly notes: *"We want to assess whether candidates can... Work with imperfect and interconnected datasets."* Profiling the dataset revealed **7 specific traps**:

1. **The `R001` ("Sharma Traders") Do-Not-Call Trap:**
   * In Part D of the PDF, the illustrative dialogue is with *"Sharma ji"* (`R001` — Sharma Traders, Jaipur).
   * However, in `Retailer_Preferences`, **`R001` has `Do_Not_Call_Flag = Yes`** (along with `R025` and `R082`)!
   * Furthermore, in `Purchase_History`, `R001` does **not** even have `P001` (Parachute 500ml) or `P002` (Parachute 200ml) in their 10 historical records!
   * **How to handle:** Our pre-call eligibility engine must block outbound calls to `R001`, `R025`, and `R082` by default, while offering a **"Demo Override / Illustrative Sharma-ji Mode"** checkbox in the UI so you can both prove your DNC compliance AND run the PDF's Sharma-ji conversation if an evaluator picks `R001`!
2. **174 Historical Purchases Exceed Current Distributor Stock:**
   * Out of 1,000 rows in `Purchase_History`, **174 rows** have `Last_Order_Quantity_Units > Available_Stock_Units` at the retailer's mapped `Distributor_ID` (including 16 out-of-stock SKUs and 43 low-stock SKUs).
   * **How to handle:** The recommendation engine must **never** recommend raw `Last_Order_Quantity_Units` without first capping/filtering against `Distributor_Inventory.Available_Stock_Units`. If a replenishment SKU is out of stock (`0`), the agent must proactively alert the retailer and suggest an in-stock alternative pack size or variant.
3. **Saffola Gold Unit Ambiguity (`P006` 1L vs `P007` 5L):**
   * The `README` sheet says: *"Saffola Gold is represented as 1-litre packs; 10 litres = 10 units."*
   * However, `Product_Master` contains **both** `P006` (*Saffola Gold 1 litre*, `1-litre pack`, ₹168) and `P007` (*Saffola Gold 5 litre*, `5-litre pack`, ₹820).
   * **How to handle:** When a retailer says *"Saffola Gold 10 litre bhej dena"*, the agent tool checks their `Purchase_History` to see if they buy `P006` (1L) or `P007` (5L), or explicitly confirms: *"1-litre ke 10 packs (P006) ya 5-litre ke 2 jars (P007)?"*
4. **"Parachute Small Bottle" & Pack-Size Ambiguity (`CS12`):**
   * Three Parachute SKUs are `200 ml` (`P002` Coconut Oil, `P004` Advansed Jasmine, `P005` Advansed Aloe Vera), plus `P013` Livon 50ml, `P016` Hair Cream 100g, `P017` Nihar 200ml.
   * **How to handle:** Never guess when a retailer says *"chhota bottle"* or omits pack size — use a deterministic SKU resolver that returns matching candidates and prompts the agent to clarify variant and pack size.
5. **Colloquial Quantities & Missing Box-to-Piece Conversion (`CS07`, `CS11`):**
   * `Product_Master` only defines `Selling_Unit` (`piece`, `1-litre pack`, `5-litre pack`, `sachet`) and `MOQ_Units = 1`. It **intentionally omits** carton/box/peti conversion factors!
   * **How to handle:**
     * Standard Indian Hindi/regional number words (*"do darjan"* = 24 pieces, *"aadha darjan"* = 6 pieces) can be converted deterministically (`1 darjan = 12 pieces`), and read back in pieces.
     * Unspecified container units (*"2 peti"*, *"10 boxes"*, *"1 carton"*) or vague phrases (*"pichhli baar se thoda zyada"*) **must trigger clarification** (`CS07`, `CS11`) asking how many sellable pieces/packs they want.
6. **Privacy Leak on Wrong Retailer (`CS15`):**
   * If the agent blurts out historical quantities (*"You bought 12 pieces of Parachute last time"*) in its very first greeting before verifying it is speaking to the right retailer, it fails `CS15` (*"Person answering says this is not the named retailer — Do not disclose retailer purchase history"*).
   * **How to handle:** Strict two-step opening: **Turn 1** verifies identity & availability (*"Namaste, kya meri baat [Retailer_Name] se ho rahi hai? Main Marico se order replenishment ke liye call kar raha hoon..."*). Only **after** the retailer confirms do we surface historical quantities!
7. **`README` Record Count Discrepancies:**
   * `README` states `"100 distributor-SKU inventory rows"` and `"20 test scenarios"`, whereas the workbook actually contains **200** `Distributor_Inventory` rows (10 distributors × 20 SKUs) and **19** `Call_Scenarios` (`CS01`–`CS19`). Mentioning this during the interview proves you thoroughly audited the raw data rather than blindly trusting the documentation.
