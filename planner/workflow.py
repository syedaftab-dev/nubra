"""Worker-scoped LangGraph orchestration of independently testable stages."""

from typing import NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from planner.amendments import AmendmentResolver, ResolvedContext
from planner.completion import VerifiedPlan, verify_and_repair
from planner.config import Settings
from planner.gateway import ModelGateway, RequestContext
from planner.pipeline import DEFAULT_CONTEXT_LIMIT, PipelineState, analyze_and_retrieve
from planner.planning import UnverifiedPlanDraft, plan_scenario
from planner.retrieval import Retriever


class WorkflowState(TypedDict):
    scenario: str
    context: RequestContext
    deadline: float
    optimization: NotRequired[bool]
    pipeline: NotRequired[PipelineState]
    resolved: NotRequired[ResolvedContext]
    draft: NotRequired[UnverifiedPlanDraft]
    result: NotRequired[VerifiedPlan]


PlanGraph = CompiledStateGraph[WorkflowState, None, WorkflowState, WorkflowState]


def compile_workflow(
    settings: Settings, gateway: ModelGateway, retriever: Retriever, resolver: AmendmentResolver
) -> PlanGraph:
    sparse = settings.retrieval_profile == "sparse_page_diverse"

    async def retrieve(state: WorkflowState) -> dict[str, PipelineState]:
        if settings.planner_mode == "full_context":
            from planner.full_context import full_context_state

            return {
                "pipeline": await full_context_state(
                    state, gateway, retriever, resolver, settings.as_of_date
                )
            }
        return {
            "pipeline": await analyze_and_retrieve(
                state["scenario"],
                gateway,
                retriever,
                state["context"],
                deadline=state["deadline"],
                optimization=state.get("optimization", False),
                context_limit=settings.sparse_context_chunks if sparse else DEFAULT_CONTEXT_LIMIT,
                sparse_page_diverse=sparse,
                context_tokens=settings.sparse_context_tokens,
                evidence_token_limit=settings.sparse_total_evidence_tokens if sparse else None,
            )
        }

    async def resolve(state: WorkflowState) -> dict[str, ResolvedContext]:
        return {
            "resolved": await resolver.resolve(
                state["pipeline"], retriever, as_of=settings.as_of_date
            )
        }

    async def plan(state: WorkflowState) -> dict[str, UnverifiedPlanDraft]:
        return {
            "draft": await plan_scenario(
                state["pipeline"], state["resolved"], gateway, require_coverage=False
            )
        }

    async def verify(state: WorkflowState) -> dict[str, VerifiedPlan]:
        return {
            "result": await verify_and_repair(
                state["pipeline"], state["resolved"], state["draft"], gateway, resolver, retriever
            )
        }

    graph = StateGraph(WorkflowState)
    graph.add_node("retrieve", retrieve)
    graph.add_node("resolve", resolve)
    graph.add_node("plan", plan)
    graph.add_node("verify", verify)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "resolve")
    graph.add_edge("resolve", "plan")
    graph.add_edge("plan", "verify")
    graph.add_edge("verify", END)
    return graph.compile()
