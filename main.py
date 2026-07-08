"""
main.py

FastAPI entrypoint.

    POST /agent           {"request": "..."}  -> runs the full autonomous agent
    GET  /documents/{name} -> download the generated .docx
    GET  /                -> health check

Run with:
    uvicorn main:app --reload --port 8000
"""

import os
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv()

from agent import DocumentAgent

app = FastAPI(
    title="Autonomous Document Agent",
    description="Turns a natural-language request into a planned, tool-assisted, "
                 "auto-generated Word document.",
    version="1.0.0",
)

agent = DocumentAgent()
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "generated_documents")
os.makedirs(OUTPUT_DIR, exist_ok=True)


class AgentRequest(BaseModel):
    # Basic request validation / guardrail: reject empty or absurdly long input
    request: str = Field(..., min_length=5, max_length=3000)


@app.get("/")
def root():
    return {
        "status": "ok",
        "message": "POST a JSON body like {'request': '...'} to /agent",
        "llm_configured": agent.llm.is_configured(),
    }


@app.post("/agent")
def run_agent(payload: AgentRequest):
    try:
        result = agent.run(payload.request, OUTPUT_DIR)
        return result
    except Exception as e:
        # Last-resort safety net: even if something unexpected slips through
        # the agent's own retry/fallback logic, the API still fails cleanly
        # with a useful error instead of a raw 500 stack trace.
        raise HTTPException(status_code=500, detail=f"Agent failed to complete the request: {e}")


@app.get("/documents/{filename}")
def get_document(filename: str):
    safe_name = os.path.basename(filename)  # prevent path traversal
    path = os.path.join(OUTPUT_DIR, safe_name)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Document not found")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=safe_name,
    )
if __name__ == "__main__":
    import importlib

    try:
        uvicorn = importlib.import_module("uvicorn")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "uvicorn is required to run this app. Install it with 'pip install uvicorn'."
        ) from exc

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)