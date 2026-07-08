"""
tools.py

Mock "tools" the agent can call while executing its plan. In a real system
these would hit a database, CRM, calendar, or ticketing API. Here they
return realistic mock data so the assignment can be completed without
external integrations, while still demonstrating tool orchestration:
the planner decides WHICH tool a task needs, and the executor calls it.
"""

import random
from datetime import date, timedelta


def tool_budget_estimate(project_name: str) -> dict:
    base = random.randint(40, 220) * 1000
    return {
        "project_name": project_name,
        "estimated_budget_usd": base,
        "breakdown": {
            "engineering": round(base * 0.55),
            "design": round(base * 0.15),
            "qa": round(base * 0.10),
            "infrastructure": round(base * 0.10),
            "contingency": round(base * 0.10),
        },
    }


def tool_team_roster() -> list:
    return [
        {"name": "A. Sharma", "role": "Engineering Lead"},
        {"name": "P. Nair", "role": "Backend Engineer"},
        {"name": "R. Fernandes", "role": "Frontend Engineer"},
        {"name": "S. Iyer", "role": "Product Designer"},
        {"name": "M. Khan", "role": "QA Engineer"},
    ]


def tool_timeline(weeks: int = 8) -> list:
    start = date.today()
    phases = ["Discovery & Planning", "Design", "Development", "QA & Hardening", "Launch"]
    per_phase = max(1, weeks // len(phases))
    timeline = []
    current = start
    for phase in phases:
        end = current + timedelta(weeks=per_phase)
        timeline.append({
            "phase": phase,
            "start": current.isoformat(),
            "end": end.isoformat(),
        })
        current = end
    return timeline


def tool_meeting_attendees() -> list:
    return [
        {"name": "J. Verma", "role": "Product Manager"},
        {"name": "A. Sharma", "role": "Engineering Lead"},
        {"name": "L. Costa", "role": "Client Stakeholder"},
        {"name": "S. Iyer", "role": "Product Designer"},
    ]


TOOL_REGISTRY = {
    "budget_estimate": tool_budget_estimate,
    "team_roster": tool_team_roster,
    "timeline": tool_timeline,
    "meeting_attendees": tool_meeting_attendees,
}