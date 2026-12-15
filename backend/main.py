import asyncio
import logging
import os
from contextlib import asynccontextmanager
from groq import RateLimitError
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from models import ProcessTopicRequest, ProcessTopicResponse, QueryRAGRequest, QueryRAGResponse
from graph import process_topic_workflow
from agents.rag_query import query_rag
from agents import rag_builder
from utils import store_session, get_session

def _warm_model():
    try:
        rag_builder.get_embedder()
    except Exception:
        logging.getLogger(__name__).warning("MiniLM warm-up failed. Indexing will retry.")


@asynccontextmanager
async def lifespan(app):
    # Only warm a local installation. Never trigger a model download on startup.
    if (os.getenv("GROQ_API_KEY") and os.getenv("PINECONE_API_KEY")
            and (rag_builder.LOCAL_MODEL / "model.safetensors").is_file()):
        app.state.model_warmup = asyncio.create_task(asyncio.to_thread(_warm_model))
    yield


app = FastAPI(title="ScholarMind", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

@app.get("/")
@app.get("/health")
def health():
    return {"status": "healthy", "configured": all(os.getenv(k) for k in
            ("GROQ_API_KEY", "PINECONE_API_KEY"))}

@app.post("/api/process-topic", response_model=ProcessTopicResponse)
async def process_topic(request: ProcessTopicRequest):
    try:
        result = await process_topic_workflow(request.topic)
    except Exception:
        raise HTTPException(503, "Research service unavailable. Try again.") from None
    if result.get("error"):
        raise HTTPException(502, result["error"])
    if not result.get("is_valid_ai_topic"):
        raise HTTPException(422, "Choose a topic related to AI or machine learning.")
    if not result.get("papers"):
        raise HTTPException(404, "No papers found. Try a broader topic.")
    ready = result.get("rag_ready", False)
    key = result["session_id"] if ready else None
    papers = [dict(p, coverage=result.get("coverage", {}).get(p["arxiv_id"], "Not indexed"))
              for p in result["papers"]]
    response = ProcessTopicResponse(is_valid_ai_topic=True, papers=papers, session_id=key,
        comprehensive_summary=result.get("comprehensive_summary"), rag_ready=ready,
        warnings=[result[k] for k in ("index_error", "summary_error") if result.get(k)])
    if key:
        store_session(key)
    return response

@app.post("/api/query-rag", response_model=QueryRAGResponse)
def ask(request: QueryRAGRequest):
    key = str(request.session_id)
    session = get_session(key)
    if not session:
        raise HTTPException(404, "Session expired or unknown. Start a new search.")
    with session["lock"]:
        history = session["history"]
        try:
            result = QueryRAGResponse(**query_rag(key, request.question, history))
        except RateLimitError:
            raise HTTPException(429, "Answer limit reached. Wait a minute before retrying. If this persists, check Groq quota.") from None
        except Exception:
            raise HTTPException(502, "Could not retrieve an answer. Please retry.") from None
        if result.sources:
            history.append((request.question, result.answer[:800]))
            del history[:-3]
        return result
