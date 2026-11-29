# AI-Powered General Trade Telecalling – Build Challenge

## PART A: CASE STUDY OVERVIEW

### 1. The Concept
The objective is to assess candidates on their ability to translate a real business problem into a technology-enabled solution, combining business understanding, analytical thinking, product development, AI capabilities and execution.

### 2. Business Context
Marico's General Trade distribution ecosystem involves regular interactions with retailers to drive product replenishment, generate orders and strengthen retailer relationships.

A significant part of this process involves sales representatives and telecallers contacting retailers, understanding their inventory requirements, discussing products and capturing orders.

However, the existing process presents several challenges:
* Human telecallers can engage with only a limited number of retailers in a day.
* Retailers may not always be available when calls are made.
* Conversations are often transactional, with limited scope for personalised recommendations.
* Language differences and regional preferences make standardised calling difficult.
* Opportunities for cross-selling and assortment expansion may be missed.
* Calling productivity and order conversion can vary across teams and markets.

With advances in conversational AI, there is an opportunity to develop an intelligent sales agent that can independently interact with retailers over a phone call.

The AI agent should be capable of understanding the retailer's requirements, recommending relevant products, capturing orders and integrating with the distributor's order management system.

The larger opportunity is not simply to automate telecalling, but to create a scalable, intelligent and personalised sales channel.

### 3. The Challenge
**Build an AI-powered telecalling agent that can independently interact with a General Trade retailer, understand their requirements, recommend relevant Marico products and successfully capture an order through a natural voice conversation.**

The solution should simulate the experience of a real sales representative rather than a conventional automated IVR system.

Candidates will be provided with a synthetic dataset containing retailer information, product details, historical purchases, inventory and retailer preferences.

They will have the freedom to select their technology stack, AI models and development approach.

---

## PART B: CANDIDATE-FACING CASE STUDY

**Building the Next Generation of Intelligent Sales Conversations**

### Your Mission
You have been appointed as part of Marico's AI Sales Transformation Taskforce.
Your task is to conceptualise, design and build a functional prototype of an AI-powered telecalling agent that can independently engage with a General Trade retailer and successfully capture a sales order.

Your AI agent should be able to:
1. Initiate an outbound conversation with a retailer.
2. Identify the retailer and establish context.
3. Communicate naturally in the retailer's preferred language.
4. Understand the retailer's current stock and replenishment requirements.
5. Recommend relevant products based on purchase history.
6. Handle questions about products, pricing and pack sizes.
7. Understand quantities, including colloquial expressions.
8. Suggest relevant cross-sell and upsell opportunities.
9. Capture and summarise the order.
10. Seek explicit confirmation before finalising the order.
11. Generate a structured order record that can be integrated with a distributor's order management system.
12. Recognise when it cannot handle a query and escalate the conversation appropriately.

The agent should demonstrate the potential of AI to become an intelligent sales channel, not merely an automated calling mechanism.

### 4. Functional Requirements
The prototype should demonstrate the following capabilities:

| Capability | Expected functionality |
| :--- | :--- |
| **Voice interaction** | Two-way conversational voice interface |
| **Retailer identification** | Identify the retailer using the supplied data |
| **Language adaptation** | Communicate in the retailer's preferred language |
| **Personalisation** | Use historical purchase patterns to personalise conversations |
| **Product discovery** | Access the supplied product catalogue |
| **Recommendations** | Recommend relevant products based on buying patterns |
| **Inventory awareness** | Check distributor inventory before suggesting products |
| **Order capture** | Understand products, pack sizes and quantities |
| **Order validation** | Validate quantities and SKU information |
| **Order confirmation** | Read back the complete order and obtain confirmation |
| **Structured output** | Generate an order record in a structured format |
| **Exception handling** | Handle objections, callbacks, complaints and human escalation |

### 5. Expected Deliverables
Candidates will be required to submit:

#### A. Working Prototype
A functional AI telecalling agent demonstrating an end-to-end retailer interaction.

#### B. Product and Technology Architecture
* A concise explanation of the technology stack and architecture, covering voice interface, speech-to-text, text-to-speech, language model, conversation logic, recommendation engine and data integration.
* Roadmap to Scale to **5 lakh outlets called in a day**.

#### C. Business Logic
An explanation of how the agent decides:
* When to call a retailer.
* What products to recommend.
* How much to recommend.
* When to cross-sell.
* When to escalate to a human representative.

#### D. Business Impact Assessment
An explanation of how the solution could improve retailer engagement, calling productivity, order conversion, average order value, assortment penetration and cost per order.

#### E. Future Roadmap
An outline of what would be required to move from a working prototype to a production-ready solution for Marico.

---

## PART C: SYNTHETIC DATA REQUIREMENTS

Candidates will receive a companion Excel workbook containing interconnected synthetic data. The workbook is designed to support retailer-specific personalisation, product recommendations, inventory validation and scenario testing.

| Workbook sheet | Contents |
| :--- | :--- |
| **README** | Instructions, data definitions, assumptions and usage rules. |
| **Retailer_Master** | 100 fictional retailers with city, state, preferred language, outlet type, segment, distributor mapping and synthetic contact identifiers. |
| **Product_Master** | 20 illustrative SKUs with brand, product name, pack size, category, MRP, distributor billing price and selling unit. |
| **Purchase_History** | Approximately 1,000 historical retailer-SKU records, including last and previous order quantities, average monthly quantity and days since last order. |
| **Distributor_Inventory** | Distributor-SKU stock snapshots, stock status and update date. |
| **Retailer_Preferences** | Preferred calling window, language, preferred brands, purchase frequency, typical order value, cross-sell opportunity and do-not-call flag. |
| **Call_Scenarios** | 20 scenarios covering normal ordering, ambiguity, stock constraints, language switching, complaints, callbacks and escalation. |

### Data-use principles:
* All records are synthetic and illustrative; they are not actual Marico internal data.
* Use the retailer-to-distributor mapping in `Retailer_Master` when checking stock.
* `Available_Stock_Units` is a snapshot. The agent must not accept quantities greater than available stock.
* Use `Distributor_Billing_Price_INR` for illustrative order-value calculations; MRP is reference information.

---

## PART D: ILLUSTRATIVE CUSTOMER EXPERIENCE

The following is an example of the kind of interaction expected from the AI agent.

> **AI Agent:** *Namaste Sharma ji! Main Marico se bol raha hoon. Aapki dukaan par Parachute aur Saffola ke order ke liye call kiya hai. Kya abhi do minute baat kar sakte hain?*
>
> **Retailer:** Haan bataiye. Parachute ka stock thoda kam hai.
>
> **AI Agent:** *Ji Sharma ji. Aapne pichhli baar 500 ml ke 12 pieces aur 200 ml ke 8 pieces liye the. Is baar kitna order karna chahenge?*
>
> **Retailer:** 500 ml ke 15 aur 200 ml ke 10 de dijiye.
>
> **AI Agent:** *Bilkul. Ek chhota suggestion: aapke store mein Saffola Gold bhi regularly order hota hai. Kya is baar uska bhi order dena chahenge?*
>
> **Retailer:** Haan, 10 litre bhej dena.
>
> **AI Agent:** *Sharma ji, aapka order confirm kar loon? Parachute 500 ml ke 15 pieces, Parachute 200 ml ke 10 pieces aur Saffola Gold ke 10 litres. Kya main order place kar doon?*
>
> **Retailer:** Haan, confirm kar dijiye.
>
> **AI Agent:** *Thank you, Sharma ji. Aapka order successfully capture ho gaya hai. Dhanyavaad!*

The system should subsequently generate a structured order containing retailer ID, distributor ID, SKU, quantity, order value and confirmation status.

This is an illustrative interaction, not a prescribed script. Candidates are expected to develop their own conversational approach.

---

## PART E: LIVE TESTING AND EVALUATION

### 6. Surprise Scenarios
During the final demonstration, candidates should be given three randomly selected scenarios that they have not been informed about in advance.

| Scenario | What it tests |
| :--- | :--- |
| Retailer switches from Hindi to English | Multilingual adaptability |
| Retailer asks for an out-of-stock product | Inventory integration |
| Retailer complains about an incorrect previous order | Contextual reasoning |
| Retailer changes an order quantity midway | Order-state management |
| Retailer asks for 10 boxes instead of 10 pieces | Unit and quantity understanding |
| Retailer refuses an order but agrees to a callback | Conversational intelligence |

The candidate should demonstrate how the agent handles these situations live.

### 7. Evaluation Framework

| Evaluation parameter | Weight |
| :--- | :--- |
| Working prototype and functional completeness | **25%** |
| Conversation quality and naturalness | **20%** |
| Business logic and personalisation | **20%** |
| Technical architecture and integration | **15%** |
| Exception handling and reliability | **10%** |
| Commercial thinking and scalability | **10%** |
| **Total** | **100%** |

The evaluation should focus on the quality of the solution, its business relevance and the candidate's ability to explain the underlying logic.

**A visually impressive interface should not compensate for a non-functional agent.**

---

## PART F: PROPOSED EXECUTION FORMAT

### 8. Technology Guidelines
Candidates should have the freedom to choose their technology stack.
Possible components may include:
* Large Language Models for conversational intelligence.
* Speech-to-text and text-to-speech tools.
* Voice AI platforms or telephony APIs.
* Python or other suitable programming languages.
* Excel, CSV or lightweight databases for data management.
* APIs for order capture and integration.

Candidates may use publicly available APIs, open-source tools and low-code/no-code platforms, subject to applicable usage restrictions.

The challenge should assess problem-solving and the ability to build a functional solution, rather than familiarity with any one specific technology.

Any real outbound calling must be simulated or conducted only through an approved, consent-based setup. Synthetic contact details should be used.

---

## PART G: WHAT WE WANT TO ASSESS

The larger intent of this exercise is to identify candidates who can think beyond conventional management problem-solving.

We want to assess whether candidates can:
1. Understand a real business problem in an FMCG context.
2. Translate business requirements into a technology solution.
3. Work with imperfect and interconnected datasets.
4. Use AI meaningfully rather than simply adding an AI interface to an existing process.
5. Demonstrate ownership by building and testing a working prototype.
6. Think about the end user, in this case the retailer.
7. **Balance technological sophistication with commercial practicality.**
8. Identify opportunities to scale the solution across markets.
9. All logical assumptions can be taken into consideration.

### Expected Outcome
At the end of the exercise, Marico should be able to evaluate not only how candidates analyse business problems, but also how they approach building solutions.

**The central philosophy of Project is simple:**
> *Don't just tell us how AI can transform a business. Show us what you can build with it.*
>
> *All company-specific operational examples and dataset records used for this challenge will be synthetic and illustrative.*
