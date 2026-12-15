import json
import os
import time
from io import BytesIO
from pathlib import Path
from threading import Lock
import requests
from pinecone import Pinecone, ServerlessSpec
from pinecone.exceptions import NotFoundException
from pypdf import PdfReader

_model = None
_lock = Lock()
LOCAL_MODEL = Path(__file__).resolve().parents[1] / ".cache/minilm"

def get_embedder():
    global _model
    with _lock:
        if _model is None:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer(str(LOCAL_MODEL) if (LOCAL_MODEL / "model.safetensors").exists()
                                         else "all-MiniLM-L6-v2")
        return _model

def chunk_text(text, model, overlap=32):
    tokenizer = model.tokenizer
    budget = model.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False)
    offsets = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True,
                        verbose=False)["offset_mapping"]
    start = 0
    while start < len(offsets):
        end = min(start + budget, len(offsets))
        # Retokenizing a substring can change WordPiece boundaries.
        while end > start:
            passage = text[offsets[start][0]:offsets[end-1][1]]
            if len(tokenizer(passage, verbose=False)["input_ids"]) <= model.max_seq_length:
                yield passage
                break
            end -= 1
        if end == len(offsets):
            break
        start = max(start + 1, end - overlap)

def read_pages(url):
    data = BytesIO()
    deadline = time.monotonic() + 25
    with requests.get(url, stream=True, timeout=(5, 12)) as response:
        response.raise_for_status()
        for block in response.iter_content(65536):
            data.write(block)
            if data.tell() > 16000000 or time.monotonic() > deadline:
                raise ValueError("PDF limit")
    reader = PdfReader(data)
    if len(reader.pages) > 80:
        raise ValueError("Page limit")
    pages = []
    for number, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        if time.monotonic() > deadline or len(text) > 50000:
            raise ValueError("Extraction limit")
        if text:
            pages.append((number, text))
    return pages

def passages(paper, model):
    try:
        pages = read_pages(paper["pdf_url"]) if paper.get("pdf_url") else []
    except Exception:
        pages = []
    for page, text in pages or [(0, paper["abstract"])]:
        for i, chunk in enumerate(chunk_text(text, model)):
            key = f"{paper['arxiv_id']}-p{page}-c{i}"
            meta = {k: paper[k] for k in ("arxiv_id", "title", "url")}
            meta.update(text=chunk, page=page, passage=key)
            if len(json.dumps(meta).encode()) <= 36000:
                yield key, meta

def get_index(create=False):
    pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
    name = os.getenv("PINECONE_INDEX_NAME") or "research-papers-rag"
    try:
        info = pc.describe_index(name)
    except NotFoundException:
        if not create:
            raise
        info = pc.create_index(name=name, dimension=384, metric="cosine", timeout=45,
                               spec=ServerlessSpec(cloud="aws", region=os.getenv("PINECONE_REGION") or "us-east-1"))
    if info.dimension != 384 or info.metric != "cosine":
        raise ValueError("Incompatible index")
    return pc.Index(host=info.host)

def write_batch(index, model, namespace, batch):
    values = model.encode([m["text"] for _, m in batch], batch_size=32,
                          normalize_embeddings=True, show_progress_bar=False)
    vectors = [(key, vec.tolist(), meta) for (key, meta), vec in zip(batch, values)]
    if len(vectors) != len(batch):
        raise ValueError("Incomplete embedding batch")
    _upsert(index, namespace, vectors)

def _upsert(index, namespace, vectors):
    # Keep a margin below the 2 MB request limit for SDK serialization.
    if len(vectors) > 1 and len(json.dumps(vectors)) > 1_700_000:
        mid = len(vectors) // 2
        _upsert(index, namespace, vectors[:mid])
        _upsert(index, namespace, vectors[mid:])
        return
    result = index.upsert(vectors=vectors, namespace=namespace, _request_timeout=30)
    if result.upserted_count != len(vectors):
        raise ValueError("Incomplete upsert")

def build_rag_system(state):
    coverage = {}
    try:
        index = get_index(create=True)
        model = get_embedder()
        batch = []
        for paper in state["papers"]:
            for key, meta in passages(paper, model):
                coverage[paper["arxiv_id"]] = "PDF" if meta["page"] else "Abstract only"
                batch.append((key, meta))
                if len(batch) == 96:
                    write_batch(index, model, state["session_id"], batch)
                    batch.clear()
        if batch:
            write_batch(index, model, state["session_id"], batch)
        if coverage:
            return {"rag_ready": True, "coverage": coverage}
        return {"index_error": "No readable passages found. Chat unavailable."}
    except Exception:
        return {"index_error": "Indexing failed. Check Pinecone and MiniLM setup. Chat unavailable."}
