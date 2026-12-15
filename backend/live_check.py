"""Explicit, small live smoke test. Uses existing index only."""
import os
import time
from fastapi.testclient import TestClient
from main import app
from agents.rag_builder import get_index

def run():
    if not all(os.getenv(k) for k in ("GROQ_API_KEY", "PINECONE_API_KEY")):
        print("Missing provider configuration")
        return
    index = get_index()
    with TestClient(app) as client:
        for topic, question in [
            ("Retrieval-Augmented Generation", "What is the purpose of retrieval in generation?"),
            ("Vision Transformers", "How are images represented for a transformer?"),
        ]:
            start = time.monotonic()
            response = client.post("/api/process-topic", json={"topic":topic})
            print(topic, response.status_code, round(time.monotonic()-start,2), flush=True)
            if not response.is_success:
                print(response.json().get("detail"))
                break
            data = response.json()
            print([p["coverage"] for p in data["papers"]], bool(data["comprehensive_summary"]), flush=True)
            key = data["session_id"]
            if not key:
                break
            try:
                time.sleep(4)
                for query in (question, "What is today's weather in Goa?"):
                    start = time.monotonic()
                    r = client.post("/api/query-rag", json={"session_id":key,"question":query})
                    print(r.status_code, len(r.json().get("sources",[])),
                          round(time.monotonic()-start,2), flush=True)
            finally:
                index.delete(delete_all=True, namespace=key)

if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        print("Live check blocked", type(exc).__name__)
