"""Opt-in live diagnostic. Ten Groq prompts, two public PDFs, one disposable namespace."""
import json
import logging
import time
import unicodedata
from uuid import uuid4
from unittest.mock import patch

from agents import rag_builder as builder, rag_query as chat

T = "1706.03762v7"
V = "2010.11929v2"
PAPERS = [
    dict(arxiv_id=k, title=title, url="https://arxiv.org/abs/" + k,
         pdf_url="https://arxiv.org/pdf/" + k, abstract="")
    for k, title in [(T, "Attention Is All You Need"),
                     (V, "An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale")]
]
# Paper, physical page, target evidence snippet, question
CASES = [
    (T, 3, "6 identical layers", "How many identical layers make up the original Transformer encoder stack?"),
    (T, 4, "softmax", "In scaled dot-product attention, which function converts scores into weights?"),
    (T, 5, "2048", "What inner dimension does the original Transformer's position-wise feed-forward network use?"),
    (T, 7, "p100", "Which GPU model did Attention Is All You Need use for training?"),
    (T, 8, "28.4", "What BLEU did the big Transformer achieve on WMT 2014 English-to-German?"),
    (V, 3, "flattened", "How are flattened patches mapped into ViT patch embeddings?"),
    (V, 3, "1d", "What kind of position embeddings are used in the original Vision Transformer?"),
    (V, 4, "gelu", "What non-linearity is used in the Vision Transformer MLP?"),
    (V, 5, "86m", "How many parameters does ViT-Base have in the model variants table?"),
    (V, 5, "3072", "What MLP size does the ViT-Base row list?"),
]

def run():
    index = builder.get_index()
    key = "eval-" + str(uuid4())
    generate = chat.generate
    evidence = {}

    def observe(system, data, *args, **kwargs):
        evidence.update(json.loads(data)["evidence"])
        return generate(system, data, *args, **kwargs)

    try:
        result = builder.build_rag_system({"session_id": key, "papers": PAPERS})
        if list(result.get("coverage", {}).values()) != ["PDF", "PDF"]:
            raise RuntimeError("Both PDFs required")
        for _ in range(10):
            if len(index.fetch(ids=[k+"-p1-c0" for k in (T,V)], namespace=key).vectors) == 2:
                break
            time.sleep(2)
        else:
            raise TimeoutError("Visibility timeout")
        with patch.object(chat, "generate", observe):
            for i, (paper, page, snippet, question) in enumerate(CASES, 1):
                evidence.clear()
                answer = chat.query_rag(key, question + " Answer in one short sentence.", [])
                hits = []
                for item in evidence.values():
                    text = " ".join(unicodedata.normalize("NFKC", item["text"]).lower().split())
                    if item["arxiv_id"] == paper and item["page"] == page and snippet in text:
                        hits.append(item["id"])
                print(i, "target", hits, ascii(answer["answer"]), flush=True)
                for src in answer["sources"]:
                    assert src["id"] in evidence
                    text = " ".join(src["text"].split())
                    pos = max(0, text.lower().find(snippet) - 120)
                    print(src["id"], ascii(text[pos:pos+300]), flush=True)
                time.sleep(24)
    finally:
        index.delete(delete_all=True, namespace=key)
        print("Test namespace removed")

if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    try:
        run()
    except Exception as error:
        print("Evaluation stopped", type(error).__name__, getattr(error, "status_code", None))
        raise SystemExit(1) from None
