from __future__ import annotations

import logging
from typing import Any, AsyncIterator

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from litellm import completion

from .prompts import SYSTEM_PROMPT
from .tools import build_semantic_tools

logger = logging.getLogger(__name__)


class SemanticAgent:
    """LLM-powered agent that answers user questions by querying the enterprise
    semantic layer and generating SQL against the structured data source.

    Architecture (LangGraph):

        START → call_llm → [tool_call?] → tools → call_llm → … → END

    The agent follows a ReAct-style loop:
    - It always calls `get_ontology_schema` first to understand data structure.
    - Then generates and executes SQL via `execute_sql`.
    - Finally synthesises a natural language answer.
    """

    def __init__(
        self,
        llm_model: str,
        semantic_layer_url: str,
        temperature: float = 0.0,
        max_tokens: int = 4096,
        max_iterations: int = 10,
    ) -> None:
        self._llm_model = llm_model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._max_iterations = max_iterations

        self._tools = build_semantic_tools(base_url=semantic_layer_url)
        self._tool_map: dict[str, Any] = {t.name: t for t in self._tools}

        # Build LangGraph tool schema for LLM function calling
        self._tool_schemas = [t.args_schema.schema() if hasattr(t, "args_schema") else {} for t in self._tools]

        self._graph = self._build_graph()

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
        result = self._graph.invoke(
            {"messages": [HumanMessage(content=question)]},
            config={"recursion_limit": self._max_iterations * 2},
        )
        messages: list[BaseMessage] = result["messages"]
        # Return the last AI message
        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and msg.content:
                return str(msg.content)
        return "Unable to generate an answer."

    # ------------------------------------------------------------------
    # LangGraph graph construction
    # ------------------------------------------------------------------

    def _build_graph(self) -> Any:
        tool_node = ToolNode(self._tools)

        builder = StateGraph(MessagesState)
        builder.add_node("llm", self._llm_node)
        builder.add_node("tools", tool_node)

        builder.add_edge(START, "llm")
        builder.add_conditional_edges("llm", self._should_use_tools)
        builder.add_edge("tools", "llm")

        return builder.compile()

    def _llm_node(self, state: MessagesState) -> dict:
        """Call the LLM with the current message history."""
        messages = state["messages"]

        # Inject system prompt if not already present
        if not messages or not isinstance(messages[0], SystemMessage):
            messages = [SystemMessage(content=SYSTEM_PROMPT)] + list(messages)

        # Convert LangChain messages to litellm format
        lc_messages = [self._to_litellm_message(m) for m in messages]

        # Build tool definitions for function calling
        tools_for_llm = self._build_tool_definitions()

        response = completion(
            model=self._llm_model,
            messages=lc_messages,
            temperature=self._temperature,
            max_tokens=self._max_tokens,
            tools=tools_for_llm if tools_for_llm else None,
            tool_choice="auto" if tools_for_llm else None,
        )

        return {"messages": [self._litellm_response_to_lc(response)]}

    @staticmethod
    def _should_use_tools(state: MessagesState) -> str:
        """Route to 'tools' if the last AI message has tool calls, else END."""
        messages = state["messages"]
        last = messages[-1] if messages else None
        if isinstance(last, AIMessage) and last.tool_calls:
            return "tools"
        return END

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
                import json as _json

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
        # ToolMessage
        from langchain_core.messages import ToolMessage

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
        import json as _json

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
            schema = t.args_schema.model_json_schema() if hasattr(t, "args_schema") and t.args_schema else {"type": "object", "properties": {}}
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
