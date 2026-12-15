from uuid import uuid4
from langgraph.graph import StateGraph, END
from models import GraphState
from agents.validator import validate_topic
from agents.fetcher import fetch_papers
from agents.comprehensive_summarizer import generate_comprehensive_summary
from agents.rag_builder import build_rag_system

def create_research_graph():
    graph = StateGraph(GraphState)
    graph.add_node("validate_topic", validate_topic)
    graph.add_node("fetch_papers", fetch_papers)
    graph.add_node("comprehensive_summary", generate_comprehensive_summary)
    graph.add_node("rag_build", build_rag_system)
    graph.set_entry_point("validate_topic")
    graph.add_conditional_edges("validate_topic",
        lambda s: "fetch_papers" if s.get("is_valid_ai_topic") else END)
    graph.add_conditional_edges("fetch_papers",
        lambda s: ["comprehensive_summary", "rag_build"] if s.get("papers") else END)
    graph.add_edge("comprehensive_summary", END)
    graph.add_edge("rag_build", END)
    return graph.compile()

workflow = create_research_graph()

async def process_topic_workflow(topic):
    return await workflow.ainvoke({"topic": topic, "session_id": str(uuid4())})
