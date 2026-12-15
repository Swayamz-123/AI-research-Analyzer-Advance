from typing import TypedDict
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

class GraphState(TypedDict, total=False):
    topic: str
    session_id: str
    is_valid_ai_topic: bool
    papers: list[dict]
    comprehensive_summary: dict
    error: str
    summary_error: str
    index_error: str
    rag_ready: bool
    coverage: dict

class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

class ProcessTopicRequest(Input):
    topic: str = Field(min_length=1, max_length=200)

class QueryRAGRequest(Input):
    session_id: UUID
    question: str = Field(min_length=1, max_length=1500)

class SubSection(Input):
    heading: str = Field(min_length=1)
    content: str = Field(min_length=1)

class Section(SubSection):
    subsections: list[SubSection] = []

class ComprehensiveSummary(Input):
    title: str = Field(min_length=1)
    sections: list[Section] = Field(min_length=1)

class Paper(BaseModel):
    title: str
    authors: str
    abstract: str
    arxiv_id: str
    url: str
    pdf_url: str | None
    published: str | None
    coverage: str

class ProcessTopicResponse(BaseModel):
    is_valid_ai_topic: bool
    papers: list[Paper]
    comprehensive_summary: ComprehensiveSummary | None = None
    session_id: str | None = None
    rag_ready: bool = False
    warnings: list[str] = []

class Source(BaseModel):
    id: str
    title: str
    arxiv_id: str
    url: str
    text: str
    page: int | None
    similarity: float

class QueryRAGResponse(BaseModel):
    answer: str
    sources: list[Source] = []
