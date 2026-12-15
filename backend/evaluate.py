"""Synthetic passage-retention diagnostic, with exact local cosine search."""
from time import perf_counter
from statistics import median
from agents.rag_builder import get_embedder, chunk_text

FACTS = [
    ("attention", "queries and keys"), ("convolution", "local filters"),
    ("dropout", "random masking"), ("backpropagation", "chain rule"),
    ("retrieval", "nearest neighbors"), ("tokenization", "word pieces"),
    ("clustering", "centroids"), ("classification", "class labels"),
    ("regularization", "weight decay"), ("distillation", "teacher predictions"),
]

def corpus():
    for topic, fact in FACTS:
        prefix = ("The research team studies " + topic + " using a controlled experimental protocol. ") * 15
        yield prefix + f"The key mechanism for {topic} is {fact}."

def evaluate(model, old):
    passages = []
    for text in corpus():
        if old:
            words = text.split()
            passages.extend(" ".join(words[i:i+350]) for i in range(0,len(words),270))
        else:
            passages.extend(chunk_text(text, model))
    vectors = model.encode(passages, normalize_embeddings=True)
    stored = [p[:900] if old else p for p in passages]
    hits = retained = 0
    times = []
    for topic, fact in FACTS:
        retained += any(fact in p for p in stored)
        start = perf_counter()
        query = model.encode("What mechanism does " + topic + " use?", normalize_embeddings=True)
        top = (vectors @ query).argsort()[-5:]
        times.append((perf_counter()-start)*1000)
        hits += any(fact in stored[i] for i in top)
    print("original" if old else "corrected", "passages", len(stored),
          "retained", retained, "hits", hits, "median ms", round(median(times),2))

if __name__ == "__main__":
    model = get_embedder()
    model.encode("warm up")
    for old in (True, False):
        evaluate(model,old)
