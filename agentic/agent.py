from __future__ import annotations

import json as _json
import logging
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from litellm import completion

from .prompts import SYSTEM_PROMPT
from .tools import build_semantic_tools

logger = logging.getLogger(__name__)


def _truncate(s: str, max_len: int) -> str:
    """Truncate string for safe logging."""
    s = str(s).strip()
    if len(s) <= max_len:
        return s
    return s[: max_len - 3] + "..."


class SemanticAgent:
    """LLM-powered agent that answers user questions by querying the enterprise
    semantic layer and generating SQL against the structured data source.

    Architecture (LangChain ReAct loop):

        messages = [SystemMessage, HumanMessage]
        loop:
            call litellm → AIMessage
            if tool_calls → execute tools → append ToolMessages → continue
            else → break and return answer
    """

    def __init__(
        self,
        llm_model: str,
        semantic_layer_url: str,
        temperature: float = 0.0,
        max_tokens: int = 4096,
        max_iterations: int = 30,
    ) -> None:
        self._llm_model = llm_model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._max_iterations = max_iterations

        self._tools = build_semantic_tools(base_url=semantic_layer_url)
        self._tool_map: dict[str, Any] = {t.name: t for t in self._tools}

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def ask(self, question: str) -> str:
        """Synchronously answer a user question.

        Args:
            question: Natural language question from the user.

        Returns:
            Natural language answer synthesised from data query results.
        """
        logger.info("Agent ask started | question=%s", _truncate(question, 200))
        messages: list[BaseMessage] = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=question),
        ]
        tool_defs = self._build_tool_definitions()
        iteration = 0

        for iteration in range(1, self._max_iterations + 1):
            logger.info("ReAct iteration %d/%d | calling LLM (model=%s)", iteration, self._max_iterations, self._llm_model)
            lc_messages = [self._to_litellm_message(m) for m in messages]

            response = completion(
                model=self._llm_model,
                messages=lc_messages,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                tools=tool_defs if tool_defs else None,
                tool_choice="auto" if tool_defs else None,
            )

            ai_msg = self._litellm_response_to_lc(response)
            messages.append(ai_msg)

            if ai_msg.content:
                logger.info("LLM content (iteration %d): %s", iteration, _truncate(ai_msg.content, 300))
            if ai_msg.tool_calls:
                logger.info("LLM requested %d tool call(s): %s", len(ai_msg.tool_calls), [tc["name"] for tc in ai_msg.tool_calls])
            else:
                logger.info("No tool calls → finishing after iteration %d", iteration)
                break

            for tc in ai_msg.tool_calls:
                tool_name = tc["name"]
                tool_args = tc["args"]
                tool_call_id = tc["id"]
                logger.info("Executing tool | name=%s | args=%s", tool_name, tool_args)

                if tool_name not in self._tool_map:
                    result = f"ERROR: Unknown tool '{tool_name}'"
                    logger.warning("Unknown tool: %s", tool_name)
                else:
                    try:
                        result = self._tool_map[tool_name].invoke(tool_args)
                        logger.info("Tool result (%s): %s", tool_name, _truncate(str(result), 500))
                    except Exception as exc:
                        logger.error("Tool '%s' raised an error: %s", tool_name, exc)
                        result = f"ERROR: Tool execution failed — {exc}"

                messages.append(
                    ToolMessage(content=str(result), tool_call_id=tool_call_id)
                )

        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and msg.content:
                answer = str(msg.content)
                logger.info("Agent ask finished | iterations=%d | answer_length=%d", iteration, len(answer))
                return answer
        logger.warning("Agent ask finished with no answer")
        return "Unable to generate an answer."

    # ------------------------------------------------------------------
    # Message format conversion helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _to_litellm_message(msg: BaseMessage) -> dict:
        if isinstance(msg, SystemMessage):
            return {"role": "system", "content": str(msg.content)}
        if isinstance(msg, HumanMessage):
            return {"role": "user", "content": str(msg.content)}
        if isinstance(msg, AIMessage):
            lm: dict = {"role": "assistant", "content": str(msg.content) if msg.content else ""}
            if msg.tool_calls:
                lm["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": _json.dumps(tc["args"]),
                        },
                    }
                    for tc in msg.tool_calls
                ]
            return lm
        if isinstance(msg, ToolMessage):
            return {
                "role": "tool",
                "tool_call_id": msg.tool_call_id,
                "content": str(msg.content),
            }
        return {"role": "user", "content": str(msg.content)}

    @staticmethod
    def _litellm_response_to_lc(response: Any) -> AIMessage:
        """Convert a litellm ModelResponse to a LangChain AIMessage."""
        choice = response.choices[0]
        message = choice.message
        content = message.content or ""
        tool_calls = []

        if hasattr(message, "tool_calls") and message.tool_calls:
            for tc in message.tool_calls:
                try:
                    args = _json.loads(tc.function.arguments)
                except Exception:
                    args = {}
                tool_calls.append(
                    {
                        "id": tc.id,
                        "name": tc.function.name,
                        "args": args,
                        "type": "tool_call",
                    }
                )

        return AIMessage(content=content, tool_calls=tool_calls)

    def _build_tool_definitions(self) -> list[dict]:
        """Build OpenAI-compatible tool definition dicts from LangChain tools."""
        defs = []
        for t in self._tools:
            schema = (
                t.args_schema.model_json_schema()
                if hasattr(t, "args_schema") and t.args_schema
                else {"type": "object", "properties": {}}
            )
            defs.append(
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": schema,
                    },
                }
            )
        return defs
