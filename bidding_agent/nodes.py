"""Graph nodes. Each takes the shared state and returns a partial update."""
from __future__ import annotations

import logging
from typing import Any

from bidding_agent import critic, prompts
from bidding_agent import schemas as S
from bidding_agent.llm import LLMClient
from bidding_agent.schedule import check_schedule
from bidding_agent.state import BODState
from bidding_agent.tools import convert_kw_to_tons, hvac_rule_of_thumb
from config import get_settings

log = logging.getLogger(__name__)


class Nodes:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    # 1 -----------------------------------------------------------------------
    def context(self, state: BODState) -> dict[str, Any]:
        ctx = self.llm.structured("context", prompts.CONTEXT, {"project": state["project"]}, S.ProjectContext)
        return {"context": ctx.model_dump()}

    # 2 -----------------------------------------------------------------------
    def load_estimation(self, state: BODState) -> dict[str, Any]:
        payload = {"project": state["project"], "context": state["context"],
                   "critic_feedback": state.get("load_feedback")}
        loads = self.llm.react("load_estimation", prompts.LOAD_ESTIMATION, payload, S.LoadEstimate,
                               tools=[hvac_rule_of_thumb, convert_kw_to_tons])
        return {"loads": loads.model_dump(), "load_attempts": state.get("load_attempts", 0) + 1}

    def critic_load(self, state: BODState) -> dict[str, Any]:
        project = S.ProjectInput(**state["project"])
        loads = S.LoadEstimate(**state["loads"])
        auto = critic.check_loads(loads, project)
        model = self.llm.structured("critic_load", prompts.CRITIC_LOAD,
                                    {"project": state["project"], "loads": state["loads"],
                                     "automated_check_failures": auto}, S.CriticVerdict)
        verdict = critic.combine(auto, model)
        log.info("Load critic attempt %s: approved=%s %s", state["load_attempts"], verdict.approved, verdict.issues)
        return {"load_approved": verdict.approved,
                "load_feedback": None if verdict.approved else verdict.feedback,
                "critic_log": [{"stage": "load", "attempt": state["load_attempts"], **verdict.model_dump()}]}

    # 3 -----------------------------------------------------------------------
    def system_selection(self, state: BODState) -> dict[str, Any]:
        payload = {"project": state["project"], "context": state["context"], "loads": state["loads"]}
        reviews: list[dict[str, Any]] = []
        # Code-only review, so the retry happens here instead of through a critic node.
        for attempt in range(1, get_settings().critic_max_retries + 2):
            system = self.llm.structured("system_selection", prompts.SYSTEM_SELECTION, payload, S.HVACSystem)
            lines = [*system.primary_equipment, system.system_type, system.description, system.rationale]
            issues = critic.check_redundancy(lines, state["loads"]["cooling_tons"])
            verdict = S.CriticVerdict(approved=not issues, issues=issues, feedback=" ".join(issues))
            log.info("System check attempt %s: approved=%s %s", attempt, verdict.approved, issues)
            reviews.append({"stage": "system", "attempt": attempt, **verdict.model_dump()})
            if verdict.approved:
                break
            payload["critic_feedback"] = verdict.feedback
        return {"system": system.model_dump(), "critic_log": reviews}

    # 4a / 4b (parallel) — both receive the system chosen in step 3 ----------
    def cost(self, state: BODState) -> dict[str, Any]:
        payload = {"project": state["project"], "loads": state["loads"], "system": state["system"]}
        cost = self.llm.react("cost", prompts.COST, payload, S.CostEstimate)
        cost.system_type = state["system"]["system_type"]
        return {"cost": cost.model_dump()}

    def timeline(self, state: BODState) -> dict[str, Any]:
        payload = {"project": state["project"], "loads": state["loads"], "system": state["system"]}
        tl = self.llm.react("timeline", prompts.TIMELINE, payload, S.TimelineEstimate)
        tl.system_type = state["system"]["system_type"]
        schedule = check_schedule(tl.total_weeks, state["project"].get("target_completion"))
        return {"timeline": {**tl.model_dump(), "schedule": schedule}}

    # 5 -----------------------------------------------------------------------
    def generate_bod(self, state: BODState) -> dict[str, Any]:
        payload = {k: state[k] for k in ("project", "company", "context", "loads", "system", "cost", "timeline")}
        payload["critic_feedback"] = state.get("bod_feedback")
        bod = self.llm.structured("bod", prompts.BOD, payload, S.BODDocument)
        return {"bod": bod.model_dump(), "bod_attempts": state.get("bod_attempts", 0) + 1}

    def critic_bod(self, state: BODState) -> dict[str, Any]:
        bod = S.BODDocument(**state["bod"])
        auto = critic.check_bod(bod, state["cost"]["total_usd"], state["loads"]["cooling_load_kw"],
                                state["timeline"]["schedule"])
        lines = [line for s in bod.sections for line in (*s.bullets, s.body)]
        auto += critic.check_redundancy(lines, state["loads"]["cooling_tons"])
        auto += critic.check_plant_matches(lines, state["system"]["primary_equipment"])
        model = self.llm.structured("critic_bod", prompts.CRITIC_BOD,
                                    {"bod": state["bod"], "loads": state["loads"], "system": state["system"],
                                     "cost": state["cost"], "timeline": state["timeline"],
                                     "automated_check_failures": auto},
                                    S.CriticVerdict)
        verdict = critic.combine(auto, model)
        log.info("BOD critic attempt %s: approved=%s %s", state["bod_attempts"], verdict.approved, verdict.issues)
        return {"bod_approved": verdict.approved,
                "bod_feedback": None if verdict.approved else verdict.feedback,
                "critic_log": [{"stage": "bod", "attempt": state["bod_attempts"], **verdict.model_dump()}]}
