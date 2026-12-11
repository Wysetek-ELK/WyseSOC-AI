"""
AIS 4.2c — Four-Agent Investigation Intelligence Package.

Modular, logically independent agents within the existing Verdictum AI architecture:
  - AgentUnderstand (Deterministic): Rule & incident understanding -> InvestigationRequirementsContract
  - AgentInvestigate (Tool-Driven): Dynamic evidence acquisition, preservation & provenance -> InvestigationEvidenceBundle
  - AgentVerify (Deterministic): 11-dimension verification & bounded reinvestigation requests -> VerifiedInvestigationContext
  - AgentAnalyze (LLM-Assisted via Dynamic Prompt Engine): Structured security reasoning -> AgentAnalyzeOutput
  - FourAgentOrchestrator: Workflow control, tenant isolation, bounded feedback loop, durable audit trail
"""

from app.services.agents.agent_understand import AgentUnderstand
from app.services.agents.agent_investigate import AgentInvestigate, EvidencePreservationService
from app.services.agents.agent_verify import AgentVerify
from app.services.agents.dynamic_prompt_engine import DynamicPromptEngine
from app.services.agents.agent_analyze import AgentAnalyze
from app.services.agents.orchestrator import FourAgentOrchestrator

__all__ = [
    "AgentUnderstand",
    "AgentInvestigate",
    "EvidencePreservationService",
    "AgentVerify",
    "DynamicPromptEngine",
    "AgentAnalyze",
    "FourAgentOrchestrator",
]
