# ScholarMind

Explore AI research without losing sight of the source. Enter a topic, skim an overview of up to five relevance-ranked arXiv abstracts, then ask questions and inspect cited passages. A student comparing methods can check a cited PDF page before using a claim in notes.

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

React 19, JavaScript, Tailwind 4 and Vite render two views. FastAPI validates requests. LangGraph runs a fixed workflow with two parallel branches. Groq serves openai/gpt-oss-20b. The overview uses abstracts. The chat branch downloads PDFs and extracts page text with pypdf, falling back to labeled abstracts. Partial failures preserve discovered papers.

Sentence Transformers uses all-MiniLM-L6-v2 locally. Each page is split into at most 254 content tokens with 32 overlap. The same complete text is stored alongside its normalized 384-dimensional vector. Pinecone uses cosine search and one UUID namespace per session. Chat retrieves up to five matches, drops exact duplicates and asks Groq for an answer with passage IDs. Only retrieved IDs can become source cards. Inspect the excerpts yourself. ID validation cannot establish factual correctness.

## Local setup on Windows

Use Python 3.13, Node 22.14 and npm 11 as tested here. From the repository root in PowerShell:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.lock
backend/.venv/Scripts/python -m pip check
npm.cmd ci --prefix frontend
if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
```

Edit backend/.env locally. Set GROQ_API_KEY and PINECONE_API_KEY using your own accounts. Never put credentials in Vite variables. Optional PINECONE_INDEX_NAME defaults to research-papers-rag. Use a dedicated 384-dimensional cosine index. If missing, indexing requests creation on AWS in PINECONE_REGION (default us-east-1). Check account costs first. First use downloads MiniLM unless already cached. For offline use, the application also recognizes a complete model directory at backend/.cache/minilm.

Terminal one:

```powershell
cd backend
.venv/Scripts/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Terminal two:

```powershell
cd frontend
npm.cmd run dev -- --host 127.0.0.1
```

Open http://127.0.0.1:5173. The API defaults to http://localhost:8000. Set VITE_API_BASE_URL in frontend/.env.local to override. GET /health indicates process status and key presence only. Inspect /docs for POST /api/process-topic and /api/query-rag. Restart the API after changing keys.

## Verification

```powershell
cd backend
.venv/Scripts/python -m unittest -v
.venv/Scripts/python evaluate.py
cd ../frontend
node --test api.test.js
npm.cmd run lint
npm.cmd run build
```

Tests mock providers and use real local MiniLM for chunking and encoding. Evaluation uses synthetic data. See [test results](docs/FIXES_AND_TEST_RESULTS.md) before making live demo claims. Optional backend/live_check.py requires both keys and a compatible existing index, uses provider quota and removes only its own successful test namespaces.

For screenshots, run a Vision Transformers search, capture the overview and paper coverage, then ask about image patches and expand a source. Verify the excerpt against the original page. Capture a narrow-screen view separately. Keep developer tools and credentials hidden.

For the optional real-paper evaluation, run `.venv/Scripts/python evaluate_papers.py` from backend. It needs a compatible existing index and uses two pinned public PDFs, ten independent questions and live Groq quota. It removes its own temporary namespace. Run separately from a demo to avoid competing for quota. Compare answer claims against the printed excerpts. The page-and-snippet hit check alone cannot validate meaning. See [live results and the manual demo checklist](docs/FIXES_AND_TEST_RESULTS.md).

## Limitations and future work

Use locally with one worker. There is no authentication. Browser refresh loses the current view. In-memory sessions expire after 24 hours and retain three supported turns. Remote vectors persist beyond expiry. Budget for cleanup in a dedicated test index. Large or scanned PDFs may use abstracts. Provider quotas, model downloads and index visibility delays affect results. Browser timeout does not cancel server work.

Future work includes labeled real-paper evaluation, automated namespace expiry and better extraction for complex layouts. See [walkthrough](docs/PROJECT_WALKTHROUGH.md) and [interview notes](docs/INTERVIEW_PREPARATION.md).

## Attribution and rights

Adapted from the supplied AI Research Paper Multi-Agent System with RAG. The configured [origin](https://github.com/Swayamz-123/AI-research-Analyzer-Advance) could not be verified publicly. The supplied tree had no license or commit history. The original workflow and UI were inherited. This revision changes state handling, retrieval, evidence display, tests and documentation. Publication and redistribution remain blocked pending confirmation of ownership, upstream permissions and attribution requirements.
