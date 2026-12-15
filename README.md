# ScholarMind

An agentic AI research assistant for discovering, synthesizing, and querying arXiv papers with verifiable page-level citations. Enter an AI/ML topic to fetch up to five relevance-ranked arXiv papers, generate a structured multi-paper overview, and chat with the indexed PDFs through a source-grounded RAG pipeline.

## Key Engineering Highlights

- **4-Node LangGraph Workflow:** Validates topic relevance, fetches arXiv papers, and executes structured summarization and vector indexing in parallel with independent per-branch failure recovery.
- **Tokenizer-Aware Chunking & Embeddings:** Extracts PDF pages via `pypdf` (with automatic abstract fallback) and splits text using `all-MiniLM-L6-v2` WordPiece token budgets (up to 254 content tokens, 32-token overlap) to generate normalized 384-dimensional vectors.
- **Session-Isolated Vector Search:** Stores full passage metadata alongside embeddings in per-session Pinecone UUID namespaces using cosine similarity, splitting large upsert batches safely below API payload limits.
- **Citation-Validated RAG & Abstention:** Retrieves top-5 matches, deduplicates identical passages, enforces JSON responses from Groq (`openai/gpt-oss-20b`), verifies every cited ID against retrieved evidence, and abstains if evidence is missing or ungrounded.
- **Resilience & Concurrency Controls:** Uses per-session locks, bounded 3-turn conversational memory (24-hour TTL), transient Groq API retry/JSON validation recovery, and strict PDF size/page/timeout guards.

## Architecture

```mermaid
flowchart LR
  React <-->|JSON| FastAPI
  FastAPI --> LangGraph
  LangGraph --> arXiv
  LangGraph --> Groq
  LangGraph --> pypdf --> MiniLM --> Pinecone
  FastAPI --> Chat
  Chat --> MiniLM
  Chat <--> Pinecone
  Chat --> Groq
```

```mermaid
flowchart TD
  V[validate_topic] -->|accepted| F[fetch_papers]
  V -->|invalid or failure| E[END]
  F -->|empty or failure| E
  F -->|papers| S[comprehensive_summary]
  F -->|papers| B[rag_build]
  S --> E
  B --> E
```

## Tech Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic v2, LangGraph, LangChain Groq (`openai/gpt-oss-20b`)
- **RAG & Retrieval:** Sentence Transformers (`all-MiniLM-L6-v2`), Pinecone Serverless (384-dim cosine index), `pypdf`, `arxiv`
- **Frontend:** React 19, Vite 7, Tailwind CSS 4, `react-markdown`, ESLint
- **Testing:** Python `unittest` (FastAPI `TestClient` + mocked providers + real MiniLM chunking/encoding), Node built-in test runner (`node --test`)

## Project Structure

```text
.
├── backend/
│   ├── agents/
│   │   ├── llm_config.py               # Groq client wrapper & response normalization
│   │   ├── validator.py                # AI/ML topic classification node
│   │   ├── fetcher.py                  # arXiv search & metadata extraction node
│   │   ├── comprehensive_summarizer.py # Structured JSON overview generator node
│   │   ├── rag_builder.py              # PDF parsing, token-aware chunking & Pinecone upsert
│   │   └── rag_query.py                # Semantic retrieval, retry handling & citation validation
│   ├── graph.py                        # LangGraph state machine definition
│   ├── main.py                         # FastAPI app, lifespan warmup & REST endpoints
│   ├── models.py                       # GraphState & Pydantic request/response schemas
│   ├── utils.py                        # Thread-safe TTL session store
│   ├── test_app.py                     # Automated backend unit & API regression tests
│   ├── evaluate.py                     # Synthetic chunk-retention & latency diagnostic
│   ├── evaluate_papers.py              # Opt-in 10-question real-paper Hit@5 evaluation
│   └── live_check.py                   # End-to-end smoke check with live APIs
└── frontend/
    ├── src/
    │   ├── components/
    │   │   ├── TopicInput.jsx          # Search form & validation UX
    │   │   ├── PapersList.jsx          # Retrieved papers & PDF/abstract coverage badges
    │   │   ├── ComprehensiveSummary.jsx# Collapsible multi-section overview
    │   │   └── ChatInterface.jsx       # Cited Q&A chat & expandable passage cards
    │   ├── api.js                      # Fetch wrapper with timeout & safe error parsing
    │   └── App.jsx                     # Main application layout & session state
    └── api.test.js                     # Frontend API client unit tests
```

## API Endpoints

- `GET /health` — Reports server status and whether `GROQ_API_KEY` and `PINECONE_API_KEY` are configured.
- `POST /api/process-topic` — Validates an AI/ML topic, fetches up to 5 arXiv papers, and runs summarization + Pinecone indexing in parallel. Returns `session_id`, papers with coverage status, structured summary, and any non-fatal warnings.
- `POST /api/query-rag` — Accepts `session_id` and `question`, retrieves top-5 relevant passages from the session namespace, and returns a grounded answer with verifiable source objects (`id`, `title`, `arxiv_id`, `url`, `page`, `similarity`, `text`).

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs` when running locally.

## Local Setup

### Prerequisites
- Python 3.13+
- Node.js 22+ and npm
- A [Groq](https://console.groq.com/) API key and a [Pinecone](https://www.pinecone.io/) API key

### 1. Install Dependencies & Configure Environment

From the repository root (PowerShell on Windows):

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.lock
npm.cmd ci --prefix frontend
Copy-Item backend/.env.example backend/.env
```

Edit `backend/.env` with your keys:

```env
GROQ_API_KEY=your_groq_api_key
PINECONE_API_KEY=your_pinecone_api_key
PINECONE_INDEX_NAME=research-papers-rag
PINECONE_REGION=us-east-1
```

> **Note:** On first indexing, if `PINECONE_INDEX_NAME` does not exist, ScholarMind creates a 384-dimensional cosine serverless index on AWS in `PINECONE_REGION`. `all-MiniLM-L6-v2` is downloaded automatically on first use (or loaded offline from `backend/.cache/minilm` if present). Never expose API keys in `frontend/.env*`.

### 2. Run Backend & Frontend

Terminal 1 (FastAPI backend on port `8000`):

```powershell
cd backend
.venv/Scripts/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Terminal 2 (Vite frontend on port `5173`):

```powershell
cd frontend
npm.cmd run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. To point the frontend to a custom backend URL, set `VITE_API_BASE_URL` in `frontend/.env.local` (see `frontend/.env.example`).

## Testing & Evaluation

Run the automated test suites, linter, and production build:

```powershell
# Backend unit & API regression tests (mocked providers + real MiniLM chunking/encoding)
cd backend
.venv/Scripts/python -m unittest -v

# Synthetic passage-retention & cosine search latency diagnostic
.venv/Scripts/python evaluate.py

# Frontend API client tests, lint, and build
cd ../frontend
node --test api.test.js
npm.cmd run lint
npm.cmd run build
```

Optional live diagnostics (require valid `GROQ_API_KEY` and `PINECONE_API_KEY` and clean up their own temporary Pinecone namespaces):
- `backend/.venv/Scripts/python backend/live_check.py` — End-to-end live API smoke check.
- `backend/.venv/Scripts/python backend/evaluate_papers.py` — 10-question Hit@5 retrieval evaluation against two public arXiv PDFs (*Attention Is All You Need* and *ViT*).

## Known Limitations & Future Work

- **Single-Worker Session Store:** Sessions are stored in memory (`24h` TTL, 3-turn history) and are lost on server restart; remote Pinecone namespaces persist beyond in-memory expiry.
- **PDF Extraction Bounds:** Scanned PDFs or documents exceeding size/page guards (`16 MB`, `80` pages) fall back to paper abstracts.
- **Planned Improvements:** Automated Pinecone namespace TTL cleanup, Redis-backed distributed session state, and OCR/layout-aware parsing for complex multi-column papers.
