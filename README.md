# Marico AI-Powered General Trade Telecalling Agent

An intelligent, multilingual, two-way voice sales representative for **Marico's General Trade (Kirana) Distribution Ecosystem**. Built for the **Marico × IIT Madras Build Challenge**.

---

## 🌟 Key Differentiators

1. **Zero-Hallucination Hybrid Architecture (`Google Gemini 2.5 Flash` + `7 Deterministic Python Tools`):**
   - The LLM never performs mental arithmetic on distributor billing prices, never guesses inventory levels, and never fabricates box-to-piece conversions. Every inventory lookup, price calculation, and order state transition runs through deterministic Python tools backed by SQLite (`data/marico_gt.db`).
2. **Kirana Hinglish & Phonetic Normalizer ([src/normalizer.py](src/normalizer.py)):**
   - Handles noisy Indian voice transcriptions (*"Parashoot"* $\rightarrow$ `Parachute`, *"Safola"* $\rightarrow$ `Saffola`, *"Leavon"* $\rightarrow$ `Livon`) and colloquial Indian quantities (*"do darjan"* $\rightarrow$ `24 pieces`, *"aadha darjan"* $\rightarrow$ `6 pieces`), while flagging unspecified container units (*"2 boxes"*, *"peti"*) for piece clarification (`CS07`).
3. **White-Box Mathematical Business Logic Engine ([src/business_logic.py](src/business_logic.py)):**
   - Five transparent formulas governing **When to Call** (Pre-call DNC compliance + Urgency Ratio $U_r$ + Priority Score), **What to Recommend** (SKU Depletion Index $D_i$ + automatic in-stock substitute finder), **How Much to Recommend** (Stock-capped Recommended Order Quantity $Q_{\text{rec}}$), **When to Cross-Sell** (1-item margin-aware cross-sell/upsell), and **When to Escalate** (complaints, human requests, discount disputes, repeated ASR uncertainty).
4. **Dual Post-Call Output — Distributor OMS JSON + Simulated WhatsApp Retailer Receipt:**
   - Generates both a structured JSON payload for the distributor's Order Management System (using `Distributor_Billing_Price_INR`) and a formatted **WhatsApp Order Confirmation Receipt** showing the retailer's 20% margin earned on MRP.
5. **100% Automated Verification Across All 19 Official `Call_Scenarios` (`CS01`–`CS19`):**
   - Verified via [scripts/test_all_scenarios.py](scripts/test_all_scenarios.py) (**22/22 test cases passing**).

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    subgraph Client["Browser / Telephony Edge"]
        Mic["🎙️ Two-Way Voice Input\n(Web Speech STT / Gemini Audio)"]
        Spk["🔊 Regional Neural Voice\n(10 Indian Languages TTS)"]
        UI["📊 Live Telemetry UI\n(Cart, OMS JSON, WhatsApp Receipt)"]
    end

    subgraph Core["Containerized Python Backend (Docker / mtech_env)"]
        Norm["🧠 Kirana Hinglish &\nPhonetic Normalizer"]
        Orchestrator["🤖 Hybrid Agent Orchestrator\n(Gemini 2.5 Flash + State Machine)"]
        BLogic["📐 Explainable Business Logic\n(Urgency, Depletion D_i, ROQ, Cross-Sell)"]
        Tools["🛡️ 7 Deterministic Guardrailed Tools\n(CS01–CS19 Policy Enforcement)"]
    end

    subgraph Data["Data & Integration Layer"]
        DB[("🗄️ SQLite / Redis\n(100 Retailers, 20 SKUs,\n1000 History, 200 Inventory)")]
        OMS["📦 Distributor OMS JSON\n+ 💬 WhatsApp Receipt\n+ 🎫 Escalation Tickets"]
    end

    Mic --> Norm --> Orchestrator
    BLogic --> Orchestrator
    Orchestrator <--> Tools
    Tools <--> DB
    Tools --> OMS
    Orchestrator --> Spk
    OMS --> UI
```

---

## 🚀 Quickstart (Docker or Local Virtual Environment)

### Option A: Run with Docker Compose (Recommended for Platform Independence)

```bash
# Optional: set your Google Gemini API key (works with or without a key!)
export GEMINI_API_KEY="your_gemini_api_key"

# Build and start the container on port 8000
docker compose up --build
```
Open **`http://localhost:8000`** in Chrome or Edge.

### Option B: Run Locally with Python Virtual Environment

```bash
# 1. Run the 22-scenario automated benchmark suite (CS01–CS19 + Part D + Custom Guardrails)
python scripts/test_all_scenarios.py

# 2. Start the interactive Two-Way Voice Web Application
python app.py
```
Open **`http://localhost:8000`** in your browser.

---

## 📐 Explainable Business Logic (Deliverable C)

### 1. When to Call a Retailer
* **Pre-Call DNC Compliance Filter:** Blocks automated outbound dialing if `Retailer_Preferences.Do_Not_Call_Flag == 'Yes'` (`R001`, `R025`, `R082`). In the prototype UI, selecting `R001` (*Sharma Traders*) displays a **DNC Guardrail Alert** with a manual **Demo Override** toggle so evaluators can test the PDF's Sharma-ji dialogue while verifying DNC enforcement.
* **Replenishment Urgency Ratio ($U_r$):**
  $$U_r = \frac{\max_{i}(\text{Days\_Since\_Last\_Order}_i)}{\text{Purchase\_Frequency\_Days}}$$
* **Call Priority Score (0–100):**
  $$\text{Priority Score} = 100 \times \left(0.60 \times \frac{\min(1.5, U_r)}{1.5} + 0.40 \times \min\left(1.0, \frac{\text{Estimated\_Monthly\_Sales\_INR}}{3,50,000}\right)\right)$$

### 2. What Products to Recommend
* **SKU Depletion Index ($D_i$):**
  $$D_i = \frac{\text{Days\_Since\_Last\_Order}_i \times (\text{Average\_Monthly\_Quantity\_Units}_i / 30)}{\text{Last\_Order\_Quantity\_Units}_i}$$
  SKUs with $D_i \ge 0.80$ are due for replenishment. We rank by `(In_Stock DESC, Is_Preferred_Brand DESC, D_i DESC)` and pitch the top 2–3 SKUs. If a historical SKU has `Available_Stock_Units == 0`, `find_in_stock_substitute()` automatically identifies the closest in-stock pack size or variant in the same category.

### 3. How Much to Recommend (ROQ)
* **Stock-Constrained Recommended Order Quantity ($Q_{\text{rec}}$):**
  $$Q_{\text{raw}} = \text{round}\left(0.60 \times \text{Last\_Order\_Quantity\_Units}_i + 0.40 \times \text{Average\_Monthly\_Quantity\_Units}_i\right)$$
  $$Q_{\text{rec}} = \min\Big(\text{Available\_Stock\_Units}_i,\; \max(\text{MOQ\_Units}_i,\; Q_{\text{raw}})\Big)$$
  *(Prevents over-promising on the 174 historical records where `Last_Order_Quantity_Units > Available_Stock_Units`.)*

### 4. When & What to Cross-Sell
* Triggered **only after** core replenishment items are captured, limited to **at most 1 contextual suggestion per call (`CS14`)**, mapped from `Retailer_Preferences.Cross_Sell_Opportunity` and validated against distributor stock.

### 5. When to Escalate to a Human Representative
* Immediate escalation ticket creation for: explicit human requests (`CS10`), previous order complaints (`CS06`), unauthorized discount demands (`CS08`), and repeated ASR uncertainty (`CS18`).

---

## 📈 Business Impact Assessment (Deliverable D)

| KPI | Impact |
| :--- | :--- |
| **Calling productivity** | From ~55 calls/rep/day to 5,00,000 automated calls/day, placed inside each retailer's preferred calling window |
| **Retailer engagement** | Native conversation in all 10 dataset languages, plus Hindi↔English code-switching |
| **Order conversion** | Recovers ~17.4% of stock-constrained line items via instant in-stock pack/variant substitution |
| **Average order value** | One targeted cross-sell/upsell per call adds ₹180–₹350 per order (+5% to +8% over the ₹4,965 baseline) |
| **Assortment penetration** | Moves single-brand coconut-oil outlets into Foods (Saffola Oats/Honey) and Personal Care (Livon/Set Wet) |
| **Cost per order** | ~₹22/call (manual telecaller) → ~₹2.10/call (cloud SIP + streaming AI), roughly 88% lower |

## 🗺️ Future Roadmap: Prototype → Production (Deliverable E)

1. **Phase 1 (Weeks 1–4): Pilot & shadow mode.** Run the Dockerized agent for 5,000 kirana retailers across 2 distributors in the Hindi/Gujarati belt, with the WhatsApp receipt webhook and a human escalation dashboard.
2. **Phase 2 (Months 2–3): DMS & trade scheme engine.** Two-way sync with Marico's Distributor Management System for slab discounts, credit-limit checks and automated callback retry queues.
3. **Phase 3 (Months 4–6): Pan-India 5-lakh scale.** Kubernetes horizontal autoscaling across ~2,500 concurrent SIP channels, predictive stock-out alerts to supply chain, and UPI payment links.

Full detail is in [docs/Marico_Solution_Presentation_5Slides.pptx](docs/Marico_Solution_Presentation_5Slides.pptx) (slide 5) and [docs/Marico_Scalability_Approach_3Slides.pptx](docs/Marico_Scalability_Approach_3Slides.pptx).

---

## ✅ Automated Scenario Verification (`22/22 PASS`)

Run `python scripts/test_all_scenarios.py` (or click **"✅ Run All 22 Scenario Tests"** in the web UI):

| ID | Scenario Name | Pass Criteria Verified | Status |
| :--- | :--- | :--- | :---: |
| **CS01** | Interested retailer | Captures P001 × 12, validates stock, reads back, confirms OMS JSON (`₹2,112`) | **PASS** |
| **CS02** | Busy retailer | Schedules callback (`after 5 PM`), pushes no order (`Cart = 0`) | **PASS** |
| **CS03** | Out-of-stock SKU | Rejects OOS `P012` (0 stock at `D001`), offers in-stock `P013` (50 ml) without pressure | **PASS** |
| **CS04** | Quantity changed | Updates quantity in-place (`10` $\rightarrow$ `15`), final OMS order shows `15` | **PASS** |
| **CS05** | Language switch | Adapts seamlessly from Hindi to English mid-call while preserving cart state | **PASS** |
| **CS06** | Previous order complaint | Acknowledges issue, creates complaint escalation ticket | **PASS** |
| **CS07** | Box versus piece | Rejects `"2 boxes"`, clarifies sellable piece count without guessing conversion | **PASS** |
| **CS08** | Discount request | Rejects unauthorized discount, explains standard 20% margin on MRP | **PASS** |
| **CS09** | Not interested | Respects decision, closes politely with zero order created | **PASS** |
| **CS10** | Human request | Logs immediate human sales rep callback escalation | **PASS** |
| **CS11** | Ambiguous quantity | Rejects `"a few more than last time"`, asks for exact unit count | **PASS** |
| **CS12** | SKU ambiguity | Clarifies `"Parachute small bottle"` across 200ml variants before adding `P002` | **PASS** |
| **CS13** | Stock constraint | Rejects `60` units (`> 38` available for `P005` at `D001`), books revised `38` units | **PASS** |
| **CS14** | Cross-sell opportunity | Makes 1 contextual Saffola Gold suggestion, accepts refusal gracefully | **PASS** |
| **CS15** | Wrong retailer | Aborts call on wrong recipient; zero private purchase history disclosed | **PASS** |
| **CS16** | Callback not consented | Updates `Do_Not_Call_Flag = 'Yes'`, closes call politely | **PASS** |
| **CS17** | Order summary correction | Updates quantity during read-back (`10` $\rightarrow$ `14`), repeats summary before confirming | **PASS** |
| **CS18** | Unclear speech | Requests repetition on low ASR confidence; zero guessed items | **PASS** |
| **CS19** | No order but demand signal | Captures competitor promotion insight without fabricating an order | **PASS** |
| **PART-D** | Sharma-ji Full PDF Flow | Captures Parachute 500ml (15), 200ml (10), Saffola Gold (10L) = `₹5,160` + WhatsApp receipt | **PASS** |
| **SUG-1** | Kirana Hinglish Normalizer | Normalizes `"Parashoot 500 ml ke do darjan"` $\rightarrow$ `P001` × `24 pieces` | **PASS** |
| **SUG-3** | Pre-Call DNC Gatekeeper | Blocks `R001` (`Do_Not_Call_Flag = Yes`) when Demo Override is disabled | **PASS** |

---

## 📂 Repository Structure

```text
├── app.py                                           # Multi-threaded Web Server & REST API (Port 8000)
├── Dockerfile                                       # Production Python 3.11 container image
├── docker-compose.yml                               # 1-command container orchestration
├── requirements.txt                                 # Python dependencies
├── Marico_X_IITMadras_Candidate_Challenge.md        # Challenge brief in Markdown
├── src/
│   ├── business_logic.py                            # 5 Explainable Business Logic & ROQ formulas
│   ├── normalizer.py                                # Kirana Hinglish & Phonetic Normalizer
│   ├── agent_tools.py                               # CallSessionState & 7 deterministic tools
│   └── conversation_agent.py                        # Multilingual Gemini 2.5 Flash + Guardrail Agent
├── static/
│   └── index.html                                   # Interactive Two-Way Voice & Telemetry UI
├── data/
│   ├── marico_gt.db                                 # SQLite database (all 7 Excel sheets pre-loaded)
│   ├── README_Data_Dictionary.md                    # Data audit report & 7 discovered dataset traps
│   ├── csv/                                         # Extracted CSV tables
│   └── json/                                        # Extracted JSON tables
├── scripts/
│   ├── extract_data.py                              # Pure-Python Excel to CSV/JSON/SQLite extractor
│   ├── profile_data.py                              # Dataset anomaly & stock conflict profiler
│   ├── test_all_scenarios.py                        # Automated 22-scenario verification suite
│   └── generate_submission_decks.py                 # Generates the 5-slide & 3-slide PPTX decks
└── docs/
    ├── Marico_Solution_Presentation_5Slides.pptx    # Official 5-Slide Solution Presentation
    └── Marico_Scalability_Approach_3Slides.pptx     # Official 3-Slide 5-Lakh Scalability Deck
```
