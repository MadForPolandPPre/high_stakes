"""Placeholder for the LLM agent (Gemini 4 Argon).

Implement `plan_with_llm` so that it:
  1. connects to the High Stakes MCP server
     (python mcp_server/server.py --http --port 8000  ->  http://127.0.0.1:8000/mcp),
  2. sends the PlanRequest as JSON with the system prompt from AGENT_SYSTEM_PROMPT.md,
  3. lets the model call find_trips / assess_trip / get_gear_list,
  4. returns PlanResponse.model_validate_json(model_output) with generated_by="llm".

Until then the web app uses the rule-based planner (web/stub_planner.py).
If this function raises or takes longer than 45 s, the app falls back to the
rule-based planner automatically, so a broken agent never breaks the demo.
Start the web app with AGENT_MODE=llm to use it.
"""

from __future__ import annotations

from highstakes.contract import PlanRequest, PlanResponse


async def plan_with_llm(req: PlanRequest) -> PlanResponse:
    raise NotImplementedError("The AI agent isn't connected yet")
