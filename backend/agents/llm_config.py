import os
import re
from pathlib import Path
from dotenv import load_dotenv
from langchain_groq import ChatGroq

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

def generate(system, data, tokens=512, *, json_mode=False):
    model = ChatGroq(model="openai/gpt-oss-20b", temperature=0,
                     api_key=os.environ["GROQ_API_KEY"], timeout=20 if json_mode else 45,
                     max_retries=0, max_tokens=tokens)
    options = {"response_format": {"type": "json_object"}} if json_mode else {}
    result = model.invoke([("system", system), ("human", data)], **options)
    return re.sub(r"<think>.*?</think>", "", result.content, flags=re.S).strip()
