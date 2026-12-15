import arxiv
import requests

class TimedSession(requests.Session):
    def request(self, *args, **kwargs):
        kwargs["timeout"] = 20
        return super().request(*args, **kwargs)

def fetch_papers(state):
    try:
        search = arxiv.Search(query=state["topic"], max_results=5,
                              sort_by=arxiv.SortCriterion.Relevance)
        client = arxiv.Client(page_size=5, num_retries=1)
        with TimedSession() as session:
            client._session = session
            papers = []
            for result in client.results(search):
                key = result.get_short_id()
                papers.append(dict(title=result.title, authors=", ".join(a.name for a in result.authors),
                                   abstract=result.summary, arxiv_id=key,
                                   url="https://arxiv.org/abs/" + key,
                                   pdf_url="https://arxiv.org/pdf/" + key,
                                   published=result.published.date().isoformat()))
        return {"papers": papers}
    except Exception:
        return {"error": "arXiv search failed. Please retry."}
