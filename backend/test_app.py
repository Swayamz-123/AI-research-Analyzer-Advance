import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, Mock
from uuid import uuid4
from fastapi.testclient import TestClient
from main import app
import utils
from agents import rag_builder as b, rag_query as q

client = TestClient(app)
paper = dict(title="Test", authors="A", arxiv_id="123", abstract="A useful abstract",
             url="https://arxiv.org/abs/123", pdf_url="test", published="2024-01-01")
summary = '{"title":"Test","sections":[{"heading":"Method","content":"Text"}]}'

class Workflow(unittest.TestCase):
    def setUp(self):
        self.validator = self.enterContext(patch("agents.validator.generate", return_value="YES"))
        self.search = self.enterContext(patch("agents.fetcher.arxiv.Client")).return_value.results
        self.search.return_value = [NS(title="Test", authors=[], summary="Abstract",
            published=Mock(date=Mock(return_value=Mock(isoformat=lambda: "2024-01-01"))),
            get_short_id=lambda: "123")]
        self.summary = self.enterContext(patch("agents.comprehensive_summarizer.generate", return_value=summary))
        self.index = self.enterContext(patch.object(b,"get_index")).return_value
        self.model = self.enterContext(patch.object(b,"get_embedder")).return_value
        self.model.encode.return_value = [Mock()]
        self.index.upsert.return_value.upserted_count = 1
        self.parts = self.enterContext(patch.object(b,"passages", return_value=[("id", {"page":1, "text":"Evidence"})]))

    def post(self, topic="ML"):
        return client.post("/api/process-topic", json={"topic":topic})

    def test_empty(self):
        self.assertEqual(self.post(" ").status_code,422)

    def test_invalid(self):
        self.validator.return_value="NO"
        self.assertEqual(self.post().status_code,422)
        self.search.assert_not_called()

    def test_ambiguous(self):
        self.validator.return_value="NO YES"
        self.assertEqual(self.post().status_code,502)

    def test_failed_search(self):
        self.search.side_effect=RuntimeError()
        self.assertEqual(self.post().status_code,502)

    def test_empty_search(self):
        self.search.return_value=[]
        self.assertEqual(self.post().status_code,404)
        self.parts.assert_not_called()
        self.summary.assert_not_called()

    def test_parallel(self):
        data=self.post().json()
        self.assertTrue(data["rag_ready"])
        self.assertEqual(data["comprehensive_summary"]["title"],"Test")
        self.assertEqual(self.index.upsert.call_args.kwargs["namespace"],data["session_id"])
        self.assertNotEqual(data["session_id"],self.post().json()["session_id"])

    def test_zero(self):
        self.parts.return_value=[]
        self.assertFalse(self.post().json()["rag_ready"])
        self.index.upsert.assert_not_called()

    def test_write_failure(self):
        self.index.upsert.side_effect=RuntimeError("private")
        data=self.post().json()
        self.assertIsNone(data["session_id"])
        self.assertTrue(data["comprehensive_summary"])
        self.assertNotIn("private",str(data))

    def test_malformed(self):
        self.summary.return_value='{"title":"x","sections":[{}]}'
        data=self.post().json()
        self.assertTrue(data["rag_ready"])
        self.assertIsNone(data["comprehensive_summary"])
        self.assertEqual(self.summary.call_count,2)

class ResearchLatency(unittest.TestCase):
    def test_warmup_and_first_request_share_model(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from main import _warm_model

        started, release = Event(), Event()
        model = object()

        def load(_):
            started.set()
            release.wait(5)
            return model

        constructor = Mock(side_effect=load)
        with patch.object(b, "_model", None), patch.dict(
            "sys.modules", sentence_transformers=NS(SentenceTransformer=constructor)
        ), ThreadPoolExecutor(max_workers=2) as pool:
            warm = pool.submit(_warm_model)
            self.assertTrue(started.wait(5))
            request = pool.submit(b.get_embedder)
            release.set()
            warm.result()
            self.assertIs(request.result(), model)
            constructor.assert_called_once()

    def test_existing_index_needs_only_describe(self):
        with patch.dict("os.environ", PINECONE_API_KEY="test"), patch.object(b, "Pinecone") as pc:
            client = pc.return_value
            client.describe_index.return_value = NS(dimension=384, metric="cosine", host="test")
            b.get_index(create=True)
            client.describe_index.assert_called_once()
            client.has_index.assert_not_called()
            client.create_index.assert_not_called()

    def test_missing_index_uses_creation_response(self):
        with patch.dict("os.environ", PINECONE_API_KEY="test"), patch.object(b, "Pinecone") as pc:
            client = pc.return_value
            client.describe_index.side_effect = b.NotFoundException()
            client.create_index.return_value = NS(dimension=384, metric="cosine", host="test")
            b.get_index(create=True)
            client.create_index.assert_called_once()
            client.Index.assert_called_once_with(host="test")

    def test_large_payload_is_split_without_reencoding(self):
        index, model = Mock(), Mock()
        index.upsert.side_effect = lambda **kw: NS(upserted_count=len(kw["vectors"]))
        vector = Mock()
        vector.tolist.return_value = [0.0] * 384
        model.encode.return_value = [vector] * 96
        rows = [(str(i), {"text": "x" * 35600}) for i in range(96)]
        b.write_batch(index, model, "demo", rows)
        model.encode.assert_called_once()
        sent = []
        for call in index.upsert.call_args_list:
            self.assertLessEqual(len(json.dumps(call.kwargs["vectors"])), 1_700_000)
            sent.extend(row[0] for row in call.kwargs["vectors"])
        self.assertEqual(sent, [key for key, _ in rows])


class Retrieval(unittest.TestCase):
    def setUp(self):
        self.key=str(uuid4())
        utils.store_session(self.key)
        self.idx=self.enterContext(patch.object(q,"get_index")).return_value
        self.encoder=self.enterContext(patch.object(q,"get_embedder")).return_value
        self.generate=self.enterContext(patch.object(q,"generate",return_value='{"answer":"Fact","citations":["a"]}'))
        hit=NS(id="a",metadata=dict(paper, passage="a",page=2,text="Fact"),score=.8)
        self.idx.query.return_value.matches=[hit,hit]

    def ask(self,key=None,question="What is ML?"):
        return client.post("/api/query-rag",json=dict(session_id=key or self.key,question=question))

    def test_invalid(self):
        self.assertEqual(self.ask("abc").status_code,422)

    def test_expired(self):
        utils.sessions[self.key]["expires"]=0
        self.assertEqual(self.ask().status_code,404)

    def test_empty(self):
        self.idx.query.return_value.matches=[]
        self.assertEqual(self.ask().json()["answer"],q.ABSTAIN)
        self.generate.assert_not_called()

    def test_unrelated(self):
        self.generate.return_value='{"answer":"","citations":[]}'
        self.assertEqual(self.ask(question="Weather?").json()["sources"],[])

    def test_invalid_id(self):
        self.generate.return_value='{"answer":"Fact","citations":["invented"]}'
        self.assertEqual(self.ask().json()["answer"],q.ABSTAIN)

    def test_json_mode_and_malformed_answer(self):
        self.generate.return_value="bad response"
        self.assertEqual(self.ask().status_code,502)
        self.assertTrue(self.generate.call_args.kwargs["json_mode"])
        self.assertEqual(utils.sessions[self.key]["history"],[])
        self.assertEqual(self.generate.call_count, 2)

    def test_followup_recovers_without_duplicate_history(self):
        self.ask()
        self.generate.side_effect = ["{", '{"answer":"Fact","citations":["a"]}']
        self.assertEqual(self.ask(question="What rotated?").status_code, 200)
        self.assertEqual(len(utils.sessions[self.key]["history"]), 2)
        self.assertEqual(self.generate.call_args_list[-1], self.generate.call_args_list[-2])

    def test_transient_provider_retry(self):
        import httpx
        from groq import APIStatusError
        response = httpx.Response(503, request=httpx.Request("POST", "https://example.org"))
        self.generate.side_effect = [APIStatusError("temporary", response=response, body=None),
                                     '{"answer":"Fact","citations":["a"]}']
        with patch.object(q, "sleep"):
            self.assertEqual(self.ask().status_code, 200)

    def test_long_quota_wait_is_reported_without_retry(self):
        import httpx
        from groq import RateLimitError
        response = httpx.Response(429, headers={"retry-after": "90"},
                                  request=httpx.Request("POST", "https://example.org"))
        self.generate.side_effect = RateLimitError("private", response=response, body=None)
        result = self.ask()
        self.assertEqual(result.status_code, 429)
        self.assertNotIn("private", result.text)
        self.generate.assert_called_once()

    def test_groq_json_rejection_without_code_attribute(self):
        import httpx
        from groq import BadRequestError
        response = httpx.Response(400, request=httpx.Request("POST", "https://example.org"))
        rejection = BadRequestError("invalid JSON", response=response,
                                    body={"error": {"code": "json_validate_failed"}})
        self.generate.side_effect = [rejection, '{"answer":"Fact","citations":["a"]}']
        with patch.object(q, "sleep"):
            self.assertEqual(self.ask().status_code, 200)
        self.assertEqual(self.generate.call_count, 2)

    def test_provider_error(self):
        self.generate.side_effect=ValueError("private")
        self.assertEqual(self.ask().status_code,502)

    def test_namespace_history(self):
        self.assertEqual(len(self.ask().json()["sources"]),1)
        self.ask(question="Why?")
        self.assertIn("What is ML?", self.encoder.encode.call_args.args[0])
        other=str(uuid4())
        utils.store_session(other)
        self.ask(other,"Why?")
        self.assertEqual(self.idx.query.call_args.kwargs["namespace"],other)
        self.assertEqual(json.loads(self.generate.call_args.args[1])["history"],[])

class Chunks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=b.get_embedder()

    def test_overlap_no_tail(self):
        words=" ".join(["test"]*476)
        chunks=list(b.chunk_text(words,self.model))
        self.assertEqual([len(x.split()) for x in chunks],[254,254])
        self.assertEqual(self.model.encode(chunks).shape,(2,384))

    def test_subwords(self):
        for chunk in b.chunk_text("multidimensionality "*400,self.model):
            self.assertLessEqual(len(self.model.tokenizer(chunk)["input_ids"]),256)

    def test_storage(self):
        text=("science "*200).strip()
        with patch.object(b,"read_pages",return_value=[(3,text)]):
            index=Mock()
            index.upsert.return_value.upserted_count=1
            b.write_batch(index,self.model,"demo",list(b.passages(paper,self.model)))
            meta=index.upsert.call_args.kwargs["vectors"][0][2]
            self.assertEqual((meta["page"],meta["text"]),(3,text))

    def test_failed_download(self):
        with patch.object(b,"read_pages",side_effect=TimeoutError()):
            self.assertEqual(next(b.passages(paper,self.model))[1]["page"],0)

    def test_empty_pdf(self):
        with patch.object(b,"read_pages",return_value=[]):
            self.assertEqual(next(b.passages(paper,self.model))[1]["text"],paper["abstract"])
