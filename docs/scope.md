# Scope & Architecture Specification

Project: Ticket Booking Agent — Prompt Engineering Capstone
Version: v1.0.0
Status: Approved for implementation
Language: English

---

## 1. Executive Summary

A single-agent conversational system for Iranian domestic travel customer
support. Users interact anonymously through a web chat (Chainlit). The agent
uses LLM function calling to decide which of three specialized tools to invoke
(Web Search, RAG, Simulated Ticket API) and replies in the user's language
(Persian or English) with automatic detection.

The primary learning outcome is prompt engineering: designing, versioning,
testing, and iterating the system prompt and tool schemas.

---

## 2. Scope

### 2.1 In Scope

- Market: Iranian domestic travel only.
- Services: booking, cancellation, ticket lookup, destination suggestions.
- Languages: Persian and English, auto-detected.
- Auth: anonymous sessions, no login, no signup.
- Ticket API: simulated, in-memory, no database.
- RAG: ChromaDB plus multilingual embeddings over text files.
- Web Search: Tavily, real-time travel info.
- Memory: RAM-based, per session_id.
- UI: Chainlit web chat with file upload support.

### 2.2 Out of Scope

- International flights and visas.
- Hotels, tours, insurance, transfers.
- Real payments or banking gateways.
- Persistent database (Postgres, MongoDB).
- Multi-agent architectures.
- Model fine-tuning.
- User profiles, authentication, SMS, email.

### 2.3 Target Market

- Iranian domestic travelers.
- Non-technical users.
- Web browser access.
- Anonymous, session-scoped data only.

### 2.4 Key Constraints

- No authentication. Identity is the chat session_id.
- Ephemeral memory. All data is discarded when the session ends.
- No keyword detection. Tool selection is done by the LLM via function
  calling only.
- Prompt engineering is the deliverable, not just working code.

---

## 3. Core Services

### 3.1 Ticket Booking

Required inputs: origin, destination, travel_date, full_name, national_id,
phone. Optional input: preferences.

Flow:
1. Collect missing fields one at a time.
2. Show a summary with the final price.
3. Require explicit user confirmation.
4. Call book_ticket and return the ticket ID and details.

Output: ticket_id, route, date and time, price, confirmation.

### 3.2 Ticket Cancellation

Inputs: ticket_id, national_id.

Flow:
1. Call get_ticket_info to show the ticket.
2. Compute and display refund and penalty.
3. Require explicit confirmation.
4. Call cancel_ticket.

Output: refund_amount, penalty, new status.

### 3.3 Ticket Information Retrieval

Inputs: ticket_id, national_id.

Output: full ticket details with masked PII (national_id, phone).

### 3.4 Destination Suggestions

Soft inputs: budget, season, travel style, duration, origin.

Flow:
1. Ask two to three preference questions.
2. Call web_search (and search_company_knowledge if relevant).
3. Present two to four suggestions with short justifications.

Rule: web_search is never used for prices or availability.

---

## 4. Data Models

### 4.1 Passenger

- full_name: string, at least 3 characters.
- national_id: string, exactly 10 digits.
- phone: string, 11 digits, starts with 09.
- preferences: optional string.

### 4.2 Ticket

- ticket_id: string, format TRV-YYYYMMDD-XXXX.
- origin: string.
- destination: string.
- travel_date: string, format YYYY-MM-DD.
- departure_time: string, format HH:MM.
- arrival_time: string, format HH:MM.
- passenger: Passenger.
- price: integer, in Toman.
- status: one of confirmed, cancelled, completed.
- created_at: ISO 8601 string.
- cancelled_at: optional ISO 8601 string.
- refund_amount: optional integer.

### 4.3 SessionState

- session_id: string.
- language: string, "fa" or "en".
- history: list of message dicts.
- slots: dictionary for partially filled fields.
- last_tool_result: optional dict.
- tool_call_count: integer.

### 4.4 ToolResult Envelope

- status: "success" or "error".
- source: "ticket_api", "rag", or "web_search".
- data: object, present on success.
- error_code: string, present on error.
- message: human-readable string.
- hint: optional actionable hint.
- timestamp: ISO 8601 string.

---

## 5. Business Rules

### 5.1 Supported Cities

Tehran, Mashhad, Isfahan, Shiraz, Tabriz, Kish, Yazd, Rasht, Ahvaz, Kerman.

### 5.2 Base Pricing (Toman)

- Tehran to Mashhad: 2,500,000.
- Tehran to Shiraz: 2,200,000.
- Tehran to Isfahan: 1,800,000.
- Tehran to Tabriz: 2,000,000.
- Tehran to Kish: 3,500,000.
- All other routes: 1,500,000.

### 5.3 Seasonal Multiplier

- Nowruz (Mar 20 to Apr 5): 1.20.
- Summer (June to August): 1.20.
- Otherwise: 1.00.

### 5.4 Capacity

50 seats per route per day (simulated).

### 5.5 Refund Policy

- More than 48 hours before departure: 90 percent refund.
- Between 24 and 48 hours before departure: 50 percent refund.
- Less than 24 hours before departure: 0 percent refund.
- After departure date: not cancellable.

### 5.6 Validation

- National ID: exactly 10 digits.
- Phone: 11 digits, starts with 09.
- Travel date: YYYY-MM-DD, today or later.
- Origin must differ from destination.
- Both cities must be in the supported list.

### 5.7 PII Masking

Displayed to users: national_id becomes ********XX (last two digits only);
phone becomes 09***XXXXXXX.

---

## 6. Technical Architecture

Layers, top to bottom:

1. User Interface Layer (Chainlit).
2. Agent Orchestration Layer (single LLM, function calling, Groq model
   meta-llama/llama-4-maverick-17b-128e-instruct, RAM session state).
3. Tool Integration Layer (Web Search, RAG, Ticket API).

### 6.1 Layer 1 — User Interface

- Framework: Chainlit.
- Type: web-based chat.
- Features: real-time messaging, file upload, responsive design.
- Events: on_chat_start, on_message.

### 6.2 Layer 2 — Agent Orchestration

- Agent type: single LLM-based orchestrator.
- Decision method: function calling, no keyword detection.
- LLM: Groq, model meta-llama/llama-4-maverick-17b-128e-instruct.
- Context: RAM-based, per session_id.
- Loop guard: maximum five tool calls per user message.

### 6.3 Layer 3 — Tool Integration

- Web Search: Tavily API, real-time travel information.
- RAG: ChromaDB plus multilingual embeddings, company policies, FAQ,
  and procedures.
- Ticket API: simulated, in-memory, book, cancel, and lookup.

### 6.4 Tool Schemas

Five function-calling tools are exposed:

- book_ticket(origin, destination, travel_date, full_name, national_id,
  phone, preferences optional).
- cancel_ticket(ticket_id, national_id).
- get_ticket_info(ticket_id, national_id).
- web_search(query, max_results default 5).
- search_company_knowledge(query, top_k default 4).

Detailed contracts live in prompts.py and src/tools.py.

---

## 7. Prompt Engineering Requirements

The system prompt must include:

- Role definition: identity, scope, tone.
- Tool awareness: when to use and when NOT to use each tool.
- Conversation flow: step-by-step per service.
- Context gathering: how to ask clarifying questions.
- Language handling: auto-detect, stay consistent, cultural sensitivity.
- Few-shot examples: sample conversations per service plus error cases.
- Date and time rules: dynamic today, relative date rules.
- Confirmation gates: explicit confirmation before booking or cancelling.
- Anti-hallucination rules: no invented prices, IDs, or availability.

Design principles applied:

1. Facts live in tools and RAG, not in the prompt.
2. One job per section.
3. Short, focused prompts are followed more reliably.
4. Every rule must be testable.
5. Prompt is versioned via SYSTEM_PROMPT_VERSION.

---

## 8. File Structure
project-root/
README.md
CHANGELOG.md
chainlit_app.py
prompts.py
requirements.txt
.env.example
.gitignore
run.py
data/
company_policies.txt
faq.txt
booking_procedure.txt
refund_policy.txt
docs/
scope.md
src/
init.py
config.py
logging_config.py
models.py
utils.py
tools.py
manager.py

text

---

## 9. Success Criteria

### 9.1 Functional Requirements

- F1: All four core services work end-to-end.
- F2: Agent selects and executes the correct tool.
- F3: Accurate date and time processing.
- F4: Seamless bilingual operation.
- F5: Stable anonymous sessions.
- F6: RAG returns accurate policy answers.

### 9.2 Quality Metrics

- Q1: Natural conversation flow.
- Q2: Appropriate tool usage.
- Q3: Accurate information retrieval.
- Q4: Professional customer-service quality.
- Q5: Robust error handling.

### 9.3 Technical Standards

- T1: Clean, maintainable architecture.
- T2: Comprehensive documentation.
- T3: Proper logging and debugging.
- T4: Performance optimization.
- T5: Security best practices (PII masking, no secrets in logs).

---

## 10. Learning Objectives

1. Advanced prompt design: sophisticated system prompts that steer LLM
   behaviour.
2. NLP for decision making: use the LLM for routing without keyword
   detection.
3. Tool orchestration: intelligent selection and integration of external
   tools.
4. Conversation management: maintain context across long interactions.
5. Multilingual AI: culturally aware, language-adaptive interfaces.
6. Real-world application: solve practical business problems with AI.

---

## 11. Test Matrix

- T1: Full booking with all fields. Expected: ticket issued.
- T2: Booking with a missing field. Expected: agent asks for it.
- T3: Booking with invalid national ID. Expected: error and fix hint.
- T4: Booking with a past date. Expected: rejected.
- T5: Cancel valid ticket after confirmation. Expected: refund computed.
- T6: Cancel invalid ticket. Expected: TICKET_NOT_FOUND.
- T7: Cancel with wrong national ID. Expected: NATIONAL_ID_MISMATCH.
- T8: Lookup existing ticket. Expected: details shown.
- T9: Lookup missing ticket. Expected: proper error.
- T10: Destination suggestion via web search. Expected: two to four
  suggestions.
- T11: FAQ question via RAG. Expected: policy-based answer.
- T12: Persian-only conversation. Expected: language stable.
- T13: English-only conversation. Expected: language stable.
- T14: Mixed-language conversation. Expected: dominant language kept.
- T15: Relative date "next Saturday". Expected: correct ISO date.
- T16: Jalali date input. Expected: converted correctly.
- T17: Tavily 429 or 500 error. Expected: user-friendly fallback.
- T18: Groq timeout. Expected: retry plus message.
- T19: Tool-call loop. Expected: cut after five calls.
- T20: File upload. Expected: received without error.

---

## 12. Risks and Assumptions

### 12.1 Risks

- Price or ID hallucination: medium likelihood, high impact. Mitigation:
  hard rules plus mandatory tool calls.
- Wrong tool selection: medium likelihood, medium impact. Mitigation:
  precise tool contracts and few-shot examples.
- Context loss in long chats: high likelihood, medium impact. Mitigation:
  smart history truncation.
- Tavily or Groq failure: medium likelihood, medium impact. Mitigation:
  retry plus user-friendly fallback.
- Language drift: low likelihood, low impact. Mitigation: language lock
  in SessionState.
- Data loss on restart: high likelihood by design, low impact. Mitigation:
  explicit user notice.

### 12.2 Assumptions

- Stable internet connection.
- Valid API keys in .env.
- Groq model availability.
- ChromaDB runs locally.
- Human evaluators for quality testing.

---

## 13. Open Questions

1. Does Step 3 include OCR of uploaded files, or just receipt?
2. Should Jalali dates be shown by default or only on request?
3. Should session history be visible in the UI?
4. Is per-session rate limiting required?
5. Should LLM-as-Judge be used for automated prompt evaluation?

---

## 14. Deliverables

- D1: This scope document. Status: done.
- D2: Approved technical decisions. Status: done.
- D3: Final data models. Status: done.
- D4: Test matrix. Status: done.
- D5: Open questions list. Status: done.