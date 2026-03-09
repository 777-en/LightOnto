#!/usr/bin/env python3
"""Dual-Ontology Agent — 统一 CLI 入口。

用法:
  python main.py serve                    # 启动语义层 API
  python main.py ask "你的问题"             # 单次提问（需先启动 serve）
  python main.py ask --standalone "问题"    # 单进程模式（无需单独 serve）
  python main.py ask -q "问题" --stream     # 流式输出
  python main.py interactive               # 交互模式
  python main.py validate                  # 校验 YAML 本体
"""
from __future__ import annotations

import logging
import sys
import threading
import time

import uvicorn

from config.settings import get_settings

# Try typer for CLI; fallback to argparse
try:
    import typer
    from rich.console import Console
    from rich.logging import RichHandler
    from rich.markdown import Markdown
    from rich.panel import Panel

    HAS_TYPER = True
except ImportError:
    HAS_TYPER = False

app = typer.Typer(name="dual-ontology-agent", help="双本体智能 Data Agent CLI", add_completion=False) if HAS_TYPER else None
console = Console() if HAS_TYPER else None


def _setup_logging(debug: bool = False) -> None:
    level = logging.DEBUG if debug else logging.INFO
    if HAS_TYPER:
        logging.basicConfig(
            level=level,
            format="%(message)s",
            datefmt="[%X]",
            handlers=[RichHandler(console=console, rich_tracebacks=True)],
        )
    else:
        logging.basicConfig(level=level, format="%(levelname)s: %(message)s")
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


@app.command() if HAS_TYPER else None
def serve(
    host: str = typer.Option(None, help="Host to bind") if HAS_TYPER else "0.0.0.0",
    port: int = typer.Option(None, help="Port to bind") if HAS_TYPER else 8000,
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging") if HAS_TYPER else False,
) -> None:
    """Start the Semantic Layer API server (for structured ontology)."""
    _setup_logging(debug)
    settings = get_settings()
    _host = host or settings.app_host if HAS_TYPER else settings.app_host
    _port = port or settings.app_port if HAS_TYPER else settings.app_port

    if HAS_TYPER:
        console.print(
            Panel(
                f"[bold green]Semantic Layer API[/bold green]\n"
                f" URL: http://{_host}:{_port}\n"
                f" Docs: http://{_host}:{_port}/docs\n"
                f" Ontology: {settings.ontology_definitions_path}",
                title="Starting Server",
            )
        )
    else:
        print(f"Starting Semantic Layer API at http://{_host}:{_port}")
        print(f"Docs: http://{_host}:{_port}/docs")

    uvicorn.run(
        "structured.semantic.api:app",
        host=_host,
        port=_port,
        reload=debug,
        log_level="debug" if debug else "info",
    )


@app.command() if HAS_TYPER else None
def ask(
    question: str = typer.Argument(..., help="Natural language question") if HAS_TYPER else "",
    standalone: bool = typer.Option(False, "--standalone", help="Run without separate API server") if HAS_TYPER else False,
    semantic_url: str = typer.Option("http://localhost:8000", "--semantic-url", help="Semantic layer URL") if HAS_TYPER else "http://localhost:8000",
    stream: bool = typer.Option(False, "--stream", help="Stream output") if HAS_TYPER else False,
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging") if HAS_TYPER else False,
) -> None:
    """Ask a question and receive an AI-generated answer."""
    _setup_logging(debug)
    settings = get_settings()

    if standalone:
        _run_standalone(question, settings, stream)
    else:
        _run_remote(question, semantic_url, settings, stream)


@app.command() if HAS_TYPER else None
def interactive(
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging") if HAS_TYPER else False,
) -> None:
    """Run in interactive REPL mode."""
    _setup_logging(debug)
    from agent import run_agent_interactive
    run_agent_interactive()


@app.command() if HAS_TYPER else None
def validate(
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging") if HAS_TYPER else False,
) -> None:
    """Validate YAML ontology definition files."""
    _setup_logging(debug)
    settings = get_settings()

    from structured.semantic.ontology.loader import load_ontology_from_files

    try:
        schema = load_ontology_from_files(settings.ontology_definition_files)
        if HAS_TYPER:
            console.print(f"[bold green]✓ Ontology valid[/bold green] — {len(schema.entities)} entities loaded")
            for entity in schema.entities:
                console.print(
                    f"  [cyan]{entity.name}[/cyan] → table=[yellow]{entity.table}[/yellow] "
                    f"({len(entity.properties)} props, {len(entity.relationships)} rels)"
                )
        else:
            print(f"✓ Ontology valid — {len(schema.entities)} entities loaded")
            for entity in schema.entities:
                print(f"  {entity.name} → table={entity.table} ({len(entity.properties)} props, {len(entity.relationships)} rels)")
    except Exception as exc:
        if HAS_TYPER:
            console.print(f"[bold red]✗ Validation failed:[/bold red] {exc}")
        else:
            print(f"✗ Validation failed: {exc}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _run_standalone(question: str, settings, stream: bool) -> None:
    """Run agent in-process with semantic layer started in background thread."""
    import os
    os.environ.setdefault("ENABLE_STRUCTURED", "true")
    from structured.semantic.api import app as semantic_app

    local_port = 18765
    server_config = uvicorn.Config(semantic_app, host="127.0.0.1", port=local_port, log_level="error")
    server = uvicorn.Server(server_config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.5)

    try:
        _answer_question(question, f"http://127.0.0.1:{local_port}", settings, stream)
    finally:
        server.should_exit = True


def _run_remote(question: str, semantic_url: str, settings, stream: bool) -> None:
    _answer_question(question, semantic_url, settings, stream)


def _answer_question(question: str, semantic_url: str, settings, stream: bool) -> None:
    """Run agent and print answer."""
    import os
    os.environ["SEMANTIC_LAYER_URL"] = semantic_url

    from config.settings import get_settings
    get_settings.cache_clear()
    settings = get_settings()

    from agent import create_unified_agent, run_agent

    if HAS_TYPER:
        console.print(Panel(f"[bold]{question}[/bold]", title="Question"))

    agent = create_unified_agent()
    result = run_agent(question, agent=agent, stream=stream)

    if stream:
        for event in result:
            msgs = event.get("messages", [])
            for m in msgs:
                if hasattr(m, "content") and m.content:
                    tc = getattr(m, "tool_calls", None) or []
                    if not tc:
                        print(m.content, end="", flush=True)
        print()
    else:
        messages = result.get("messages", [])
        for msg in reversed(messages):
            if hasattr(msg, "content") and msg.content:
                if not (getattr(msg, "tool_calls", None) or []):
                    answer = str(msg.content)
                    if HAS_TYPER:
                        console.print(Panel(Markdown(answer), title="Answer", border_style="green"))
                    else:
                        print("回答:", answer)
                    break


# ---------------------------------------------------------------------------
# Entry point (argparse fallback when typer not installed)
# ---------------------------------------------------------------------------


def _main_argparse():
    """Fallback CLI using argparse."""
    import argparse
    parser = argparse.ArgumentParser(description="双本体智能 Data Agent")
    sub = parser.add_subparsers(dest="cmd", help="Commands")

    p_ask = sub.add_parser("ask", help="Ask a question")
    p_ask.add_argument("question", nargs="?", default="", help="Question to ask")
    p_ask.add_argument("--standalone", action="store_true", help="Run without separate server")
    p_ask.add_argument("--semantic-url", default="http://localhost:8000", help="Semantic layer URL")
    p_ask.add_argument("--stream", action="store_true", help="Stream output")
    p_ask.add_argument("--debug", action="store_true")

    p_interactive = sub.add_parser("interactive", help="Interactive REPL")
    p_interactive.add_argument("--debug", action="store_true")

    p_serve = sub.add_parser("serve", help="Start semantic layer API")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--debug", action="store_true")

    p_validate = sub.add_parser("validate", help="Validate YAML ontology")
    p_validate.add_argument("--debug", action="store_true")

    args = parser.parse_args()

    if args.cmd == "ask":
        ask(args.question or "有哪些类型的实体和关系？", args.standalone, args.semantic_url, args.stream, args.debug)
    elif args.cmd == "interactive":
        interactive(args.debug)
    elif args.cmd == "serve":
        serve(args.host, args.port, args.debug)
    elif args.cmd == "validate":
        validate(args.debug)
    else:
        parser.print_help()
        print("\n示例:")
        print('  python main.py ask "知识图谱中有哪些类型的实体和关系？"')
        print('  python main.py ask --standalone "来自上海的客户共有几位？"')
        print("  python main.py interactive")
        print("  python main.py serve")
        print("  python main.py validate")


if __name__ == "__main__":
    if HAS_TYPER:
        app()
    else:
        _main_argparse()
