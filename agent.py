"""
agent.py

The autonomous agent itself. Three stages, each independently testable:

  1. plan()    -> asks the LLM to turn a natural-language request into a
                  structured task list (its own TODO list), choosing a
                  document type and flagging any assumptions it had to make.
  2. execute() -> walks the task list, calling mock tools where the plan
                  calls for them, and asking the LLM to draft the content
                  for each section using that data.
  3. run()     -> orchestrates plan + execute + document generation and
                  returns a single JSON-able result.

Both plan() and execute() are protected by the LLMClient's retry/fallback
logic (see llm_client.py), and each also has a pure-Python deterministic
fallback path so the agent still produces a complete, valid document even
if the LLM is unreachable.
"""

import json
import re
import uuid
from typing import Tuple

from llm_client import LLMClient
from tools import TOOL_REGISTRY
from docgen import build_docx

SUPPORTED_DOC_TYPES = [
    "proposal", "meeting minutes", "project plan", "business report",
    "technical design", "sop", "product specification"
]


def _extract_json(text: str) -> dict:
    """LLMs sometimes wrap JSON in prose or code fences. Pull the JSON out."""
    text = text.strip()
    text = re.sub(r"^```(json)?", "", text.strip())
    text = re.sub(r"```$", "", text.strip())
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in LLM response")
    return json.loads(match.group(0))


class DocumentAgent:
    def __init__(self):
        self.llm = LLMClient()

    # ------------------------------------------------------------------
    # STAGE 1: PLANNING
    # ------------------------------------------------------------------
    def plan(self, request: str) -> Tuple[dict, str]:
        system_prompt = (
            "You are an autonomous planning agent. Given a user's natural-language "
            "request, decide what business document should be produced and break the "
            "work into a concrete task list you will execute yourself. "
            f"The document_type MUST be one of: {SUPPORTED_DOC_TYPES}. "
            "If the request is ambiguous, missing information, or has conflicting "
            "requirements, do NOT ask the user anything -- make the most reasonable "
            "assumption a competent professional would make, note it in 'assumptions', "
            "and proceed. Respond with ONLY a JSON object, no prose, no markdown fences, "
            "matching this exact schema:\n"
            "{\n"
            '  "document_type": "one of the allowed types",\n'
            '  "title": "a specific, professional document title",\n'
            '  "assumptions": ["list of any assumptions made, empty list if none"],\n'
            '  "tasks": [\n'
            '    {"id": 1, "name": "short task name", "description": "what this task produces",\n'
            '     "tool": "one of [budget_estimate, team_roster, timeline, meeting_attendees, null]"}\n'
            "  ]\n"
            "}\n"
            "Produce 4 to 7 tasks. Each task should map to one section of the final document."
        )
        user_prompt = f"User request: {request}"

        raw, source = self.llm.call(
            system_prompt,
            user_prompt,
            json_mode=True,
            max_retries=2,
            fallback_fn=lambda: json.dumps(self._fallback_plan(request)),
        )

        try:
            plan_data = _extract_json(raw)
        except Exception:
            # LLM returned malformed JSON even after "succeeding" -> use fallback plan
            plan_data = self._fallback_plan(request)
            source = "fallback"

        plan_data.setdefault("assumptions", [])
        plan_data.setdefault("tasks", [])
        return plan_data, source

    def _fallback_plan(self, request: str) -> dict:
        """Deterministic, rule-based plan used when the LLM is unavailable."""
        lower = request.lower()
        if "meeting" in lower or "minutes" in lower:
            doc_type = "meeting minutes"
        elif "proposal" in lower:
            doc_type = "proposal"
        elif "sop" in lower or "procedure" in lower:
            doc_type = "sop"
        elif "spec" in lower or "specification" in lower:
            doc_type = "product specification"
        elif "design" in lower or "architecture" in lower:
            doc_type = "technical design"
        elif "plan" in lower:
            doc_type = "project plan"
        else:
            doc_type = "business report"

        assumptions = [
            "The LLM planning service was unavailable, so a deterministic "
            "rule-based planner selected the document type from keywords in the request.",
            "Mock data was used for any figures (budget, dates, team members) "
            "since no real system integration was specified.",
        ]

        tasks = [
            {"id": 1, "name": "Executive Summary", "description": "Summarize the purpose and outcome.", "tool": None},
            {"id": 2, "name": "Background", "description": "Context for why this document exists.", "tool": None},
            {"id": 3, "name": "Team & Ownership", "description": "Who is involved.", "tool": "team_roster"},
            {"id": 4, "name": "Timeline", "description": "Key phases and dates.", "tool": "timeline"},
            {"id": 5, "name": "Budget", "description": "Estimated cost breakdown.", "tool": "budget_estimate"},
            {"id": 6, "name": "Next Steps", "description": "Concrete follow-up actions.", "tool": None},
        ]

        return {
            "document_type": doc_type,
            "title": request.strip()[:80].rstrip(".") or "Untitled Document",
            "assumptions": assumptions,
            "tasks": tasks,
        }

    # ------------------------------------------------------------------
    # STAGE 2: EXECUTION
    # ------------------------------------------------------------------
    def execute(self, request: str, plan_data: dict) -> Tuple[list, list, list]:
        sections = []
        tables = []
        tool_log = []

        for task in plan_data.get("tasks", []):
            tool_name = task.get("tool")
            tool_data = None

            if tool_name and tool_name in TOOL_REGISTRY:
                if tool_name == "budget_estimate":
                    tool_data = TOOL_REGISTRY[tool_name](plan_data.get("title", "the project"))
                else:
                    tool_data = TOOL_REGISTRY[tool_name]()
                tool_log.append({"task": task.get("name"), "tool_called": tool_name})

                table = self._tool_data_to_table(tool_name, tool_data)
                if table:
                    tables.append(table)

            body = self._write_section(request, plan_data, task, tool_data)
            sections.append({"heading": task.get("name", "Section"), "body": body})

        return sections, tables, tool_log

    def _write_section(self, request, plan_data, task, tool_data) -> str:
        system_prompt = (
            "You are drafting one section of a professional business document. "
            "Write 2-4 concise, well-written paragraphs (plain text, no markdown headers, "
            "no bullet asterisks) for the section described below. If structured data is "
            "provided, weave the key numbers/names into the prose naturally instead of just "
            "repeating a table."
        )
        user_prompt = (
            f"Overall document title: {plan_data.get('title')}\n"
            f"Document type: {plan_data.get('document_type')}\n"
            f"Original user request: {request}\n"
            f"Section to write: {task.get('name')} - {task.get('description')}\n"
            f"Supporting data (may be empty): {json.dumps(tool_data) if tool_data else 'none'}"
        )

        content, source = self.llm.call(
            system_prompt,
            user_prompt,
            json_mode=False,
            max_retries=2,
            fallback_fn=lambda: self._fallback_section_text(task, tool_data),
        )
        return content.strip()

    def _fallback_section_text(self, task: dict, tool_data) -> str:
        base = (
            f"This section, \"{task.get('name')}\", addresses: {task.get('description')} "
            "Because the language model service was unavailable, this content was generated "
            "using a deterministic template rather than a generative model."
        )
        if tool_data:
            base += f" Supporting data collected for this section: {json.dumps(tool_data)}."
        return base

    def _tool_data_to_table(self, tool_name: str, data):
        if tool_name == "team_roster" and isinstance(data, list):
            return {
                "heading": "Team Roster",
                "columns": ["Name", "Role"],
                "rows": [[m["name"], m["role"]] for m in data],
            }
        if tool_name == "meeting_attendees" and isinstance(data, list):
            return {
                "heading": "Attendees",
                "columns": ["Name", "Role"],
                "rows": [[m["name"], m["role"]] for m in data],
            }
        if tool_name == "timeline" and isinstance(data, list):
            return {
                "heading": "Timeline",
                "columns": ["Phase", "Start", "End"],
                "rows": [[p["phase"], p["start"], p["end"]] for p in data],
            }
        if tool_name == "budget_estimate" and isinstance(data, dict):
            rows = [[k.title(), f"${v:,}"] for k, v in data.get("breakdown", {}).items()]
            rows.append(["Total", f"${data.get('estimated_budget_usd', 0):,}"])
            return {
                "heading": "Budget Breakdown",
                "columns": ["Category", "Amount"],
                "rows": rows,
            }
        return None

    # ------------------------------------------------------------------
    # STAGE 3: ORCHESTRATION
    # ------------------------------------------------------------------
    def run(self, request: str, output_dir: str) -> dict:
        plan_data, plan_source = self.plan(request)
        sections, tables, tool_log = self.execute(request, plan_data)

        filename = f"{uuid.uuid4().hex[:8]}_{plan_data.get('document_type', 'document').replace(' ', '_')}.docx"
        doc_path = build_docx(
            output_dir=output_dir,
            filename=filename,
            title=plan_data.get("title", "Untitled Document"),
            document_type=plan_data.get("document_type", "business report"),
            assumptions=plan_data.get("assumptions", []),
            sections=sections,
            tables=tables,
        )

        return {
            "status": "success",
            "request": request,
            "document_type": plan_data.get("document_type"),
            "title": plan_data.get("title"),
            "assumptions": plan_data.get("assumptions", []),
            "plan": plan_data.get("tasks", []),
            "tool_calls": tool_log,
            "generation_source": plan_source,  # "llm" or "fallback" -- transparency for grading/demo
            "document_filename": filename,
            "download_url": f"/documents/{filename}",
            "summary": (
                f"Generated a {plan_data.get('document_type')} titled "
                f"'{plan_data.get('title')}' with {len(sections)} sections "
                f"and {len(tool_log)} tool call(s)."
            ),
        }