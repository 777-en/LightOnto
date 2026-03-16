"""Unified Agent for structured + unstructured data sources."""
from __future__ import annotations

import logging
from typing import Any, List, Optional

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import LLMResult
from langchain_core.tools import BaseTool
from langgraph.prebuilt import create_react_agent

from .llm import get_llm
from .prompts import get_system_message

logger = logging.getLogger(__name__)


def _log_single_ai_message(msg: AIMessage, step_label: str) -> None:
    """把单条 AIMessage 的思考/输出打到日志（与 log_llm_thinking 单条逻辑一致）。"""
    kwargs = getattr(msg, "additional_kwargs", None) or {}
    reasoning = kwargs.get("reasoning_content")
    if reasoning and isinstance(reasoning, str):
        logger.info("大模型思考过程 %s:\n%s", step_label, reasoning)
    if hasattr(msg, "content") and isinstance(msg.content, list):
        for block in msg.content:
            if getattr(block, "type", None) == "reasoning" and getattr(block, "text", None):
                logger.info("大模型思考过程 %s:\n%s", step_label, block.text)
    content = getattr(msg, "content", None)
    if isinstance(content, str) and content.strip():
        tool_calls = getattr(msg, "tool_calls", None) or []
        label = "大模型思考/输出 " + step_label
        if tool_calls:
            label += " (本步含 %d 个 tool_call)" % len(tool_calls)
        logger.info("%s:\n%s", label, content)


class _ThinkingSyncCallbackHandler(BaseCallbackHandler):
    """在每次 LLM 返回时立即打日志，使「思考」与「工具调用」按执行顺序交错。"""

    _step: int = 0

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        generations = getattr(response, "generations", None) or []
        for gen_list in generations:
            for gen in gen_list:
                msg = getattr(gen, "message", None)
                if isinstance(msg, AIMessage):
                    self._step += 1
                    _log_single_ai_message(msg, "[步骤 %d]" % self._step)
                    break
            else:
                continue
            break


def log_llm_thinking(messages: List[Any]) -> None:
    """把大模型思考过程打印到日志（仅在没有用 callback 时做事后汇总）。"""
    for i, msg in enumerate(messages):
        if not isinstance(msg, AIMessage):
            continue
        _log_single_ai_message(msg, "[消息 #%d]" % (i + 1))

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
    """仅收集：执行 SQL 查询工具 + 语义层 schema 工具。"""
    tools: List[BaseTool] = []
    from structured.tools import build_query_only_tools
    from agent.semantic_layer_schema_tools import get_all_semantic_layer_schema_tools
    from agent.knowledge_evidence_tools import get_knowledge_evidence_tools

    tools.extend(build_query_only_tools())
    tools.extend(get_all_semantic_layer_schema_tools())
    tools.extend(get_knowledge_evidence_tools())

    if not tools:
        raise RuntimeError("No tools available.")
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
    """Run the agent with a user question.

    使用 _ThinkingSyncCallbackHandler，在每次 LLM 返回时立即打日志，
    使「大模型思考/输出」与「Tool call start/end」按执行顺序交错。
    """
    if agent is None:
        agent = create_unified_agent()
    input_state = {"messages": [HumanMessage(content=question)]}
    thinking_callback = _ThinkingSyncCallbackHandler()
    config = {"callbacks": [thinking_callback]}
    if stream:
        return agent.stream(input_state, config=config, stream_mode="values")
    result = agent.invoke(input_state, config=config)
    return result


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
