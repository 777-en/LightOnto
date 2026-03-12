"""Unified Agent for structured + unstructured data sources."""
from __future__ import annotations

import logging
from typing import Any, List, Optional

from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool
from langgraph.prebuilt import create_react_agent

from config.settings import get_settings

from .llm import get_llm
from .prompts import get_system_message

logger = logging.getLogger(__name__)

# 日志结果预览最大长度
_TOOL_RESULT_PREVIEW_LEN = 100000


def _wrap_tool_with_logging(t: BaseTool) -> BaseTool:
    """包装工具，在每次调用前后记录日志。"""
    from langchain_core.tools import StructuredTool

    original_invoke = t.invoke

    def _logged_func(**kwargs: Any) -> Any:
        input_preview = str(kwargs)
        if len(input_preview) > _TOOL_RESULT_PREVIEW_LEN:
            input_preview = input_preview[:_TOOL_RESULT_PREVIEW_LEN] + "..."
        logger.info("Tool call start | name=%s | input=%s", t.name, input_preview)
        try:
            result = original_invoke(kwargs)
            preview = str(result)
            if len(preview) > _TOOL_RESULT_PREVIEW_LEN:
                preview = preview[:_TOOL_RESULT_PREVIEW_LEN] + "..."
            logger.info("Tool call end | name=%s | result_len=%d | preview=%s", t.name, len(str(result)), preview)
            return result
        except Exception as e:
            logger.error("Tool call error | name=%s | error=%s", t.name, e, exc_info=True)
            raise

    wrapped = StructuredTool.from_function(
        func=_logged_func,
        name=t.name,
        description=t.description,
        args_schema=t.args_schema,
    )
    if getattr(t, "_is_generated", False):
        wrapped._is_generated = True
    return wrapped


def _collect_tools() -> List[BaseTool]:
    """Collect tools based on config (unstructured + structured)."""
    settings = get_settings()
    tools: List[BaseTool] = []

    if settings.enable_unstructured or settings.enable_structured:
        from agent.ontology_tools import get_ontology_info
        tools.append(get_ontology_info)

    if settings.enable_unstructured:
        from unstructured.tools import UNSTRUCTURED_TOOLS
        tools.extend(UNSTRUCTURED_TOOLS)

    if settings.enable_structured:
        from structured.tools import build_structured_tools
        tools.extend(build_structured_tools())

    if not tools:
        raise RuntimeError(
            "No tools available. Configure ENABLE_UNSTRUCTURED and/or ENABLE_STRUCTURED."
        )
    return [_wrap_tool_with_logging(t) for t in tools]


def create_unified_agent(tools: Optional[List[BaseTool]] = None):
    """Create the unified Agent with tools from both unstructured and structured.

    Args:
        tools: Optional list of tools. If None, tools are collected from config.
    """
    llm = get_llm()
    if tools is None:
        tools = _collect_tools()
    agent = create_react_agent(
        llm,
        tools=tools,
        prompt=get_system_message(tools=tools),
    )
    return agent


def run_agent(
    question: str,
    agent=None,
    stream: bool = False,
) -> Any:
    """Run the agent with a user question."""
    if agent is None:
        agent = create_unified_agent()
    input_state = {"messages": [HumanMessage(content=question)]}
    if stream:
        return agent.stream(input_state, stream_mode="values")
    return agent.invoke(input_state)


def run_agent_interactive(agent=None):
    """Run the agent in interactive REPL mode.

    每轮问题前重新创建 agent，以加载 generate_code 新生成的工具，
    使上一轮生成的工具在下一轮即可使用。
    """
    print("=" * 60)
    print("Enterprise Semantic LLM Agent")
    print("可查询：非结构化(Neo4j+ES+图本体) / 结构化(MySQL+语义层)")
    print("输入 'quit' 或 'exit' 退出")
    print("=" * 60)

    while True:
        try:
            question = input("\n你的问题: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见!")
            break

        if not question:
            continue
        if question.lower() in ("quit", "exit", "q"):
            print("再见!")
            break

        # 每轮前重新创建 agent，动态加载新生成的工具（含上一轮 generate_code 成功的）
        agent = create_unified_agent()
        print("\n[Agent 思考中...]\n")
        result = run_agent(question, agent=agent, stream=False)
        messages = result.get("messages", [])

        for msg in reversed(messages):
            if hasattr(msg, "content") and msg.content:
                tool_calls = getattr(msg, "tool_calls", None) or []
                if not tool_calls:
                    print("回答:", msg.content)
                    break
        else:
            print("(未生成最终回答)")
