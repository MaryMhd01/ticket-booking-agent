# Ticket Booking Agent — Prompt Engineering Capstone

AI customer-service agent for **Iranian domestic travel**.

## Features
- 🎫 Ticket booking
- ❌ Ticket cancellation with refund calculation
- 🔍 Ticket information retrieval
- 🧭 Destination suggestions (real-time web search)
- 🌐 Bilingual (Persian / English) with automatic language detection
- 👤 Anonymous sessions (no auth)

## Tech stack

| Component | Technology |
|-----------|------------|
| Chat UI | Chainlit |
| LLM | Groq — `meta-llama/llama-4-maverick-17b-128e-instruct` |
| RAG | ChromaDB + multilingual embeddings |
| Web Search | Tavily |
| State | In-memory (RAM) per `session_id` |
| Python | 3.11+ |

## Project structure
project-root/
├── chainlit_app.py # Chainlit entrypoint
├── prompts.py # All prompts and templates
├── requirements.txt
├── .env.example
├── run.py # Startup script
├── data/ # RAG knowledge base (text files)
├── docs/
│ └── scope.md # Scope & architecture spec
└── src/
├── config.py # Env loading & validation
├── logging_config.py
├── models.py # Dataclasses
├── utils.py # Helpers (masking, dates, validation)
├── tools.py # Tool implementations
└── manager.py # Agent orchestration

## Status

| Component | Status |
|-----------|--------|
| Chat UI (Chainlit) | ✅ working — welcome, tool steps, reset, file receipt |
| Session management | ✅ working (RAM, per session) |
| Config loading | ✅ working |
| Logging | ✅ working |
| Data models | ✅ working |
| Utilities | ✅ working (masking, dates, validators) |
| Ticket API (book/cancel/lookup) | ✅ working — 29 tests |
| RAG (ChromaDB + embeddings) | ✅ working — 11 tests |
| Web Search (Tavily) | ✅ working — 11 tests |
| Agent (Groq + function calling) | ✅ working — 12 tests |
| Chainlit UI polish | ✅ working — 2 tests |
| Prompt v2.0.0 (lean) | ✅ active |

Total tests: **65**, all passing.
# Windows
.venv\Scripts\activate.bat
# Linux / macOS
source .venv/bin/activate

2. Install dependencies
pip install -r requirements.txt

3. Configure environment
cp .env.example .env
# Fill in your API keys in .env

4. Run
python run.py
Open http://localhost:8000