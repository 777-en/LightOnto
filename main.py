#!/usr/bin/env python3
"""Dual-Ontology Agent — 统一 CLI 入口。

用法:
  python main.py ask "你的问题"             # 单次提问
  python main.py ask "问题" --stream        # 流式输出
  python main.py interactive               # 交互模式
  python main.py validate                  # 校验 YAML 本体
"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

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

app = typer.Typer(name="enterprise-semantic-llm-agent", help="Enterprise Semantic LLM Agent CLI", add_completion=False) if HAS_TYPER else None
console = Console() if HAS_TYPER else None


def _setup_logging(debug: bool = False) -> None:
    """配置日志：同时输出到控制台和（可选）落盘文件。"""
    level = logging.DEBUG if debug else logging.INFO
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)

    # 控制台：Rich 或普通
    console_fmt = "%(message)s" if HAS_TYPER else "%(levelname)s: %(message)s"
    if HAS_TYPER:
        console_handler = RichHandler(console=console, rich_tracebacks=True)
        console_handler.setFormatter(logging.Formatter(console_fmt, datefmt="[%X]"))
    else:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(logging.Formatter(console_fmt))
    root.addHandler(console_handler)

    # 落盘：可配置路径与轮转
    settings = get_settings()
    if getattr(settings, "log_to_file", True) and getattr(settings, "log_file", None):
        log_path = settings.log_file
        try:
            log_path_obj = Path(log_path)
            log_path_obj.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_path,
                maxBytes=getattr(settings, "log_file_max_bytes", 10 * 1024 * 1024),
                backupCount=getattr(settings, "log_file_backup_count", 5),
                encoding="utf-8",
            )
            file_fmt = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
            file_handler.setFormatter(logging.Formatter(file_fmt, datefmt="%Y-%m-%d %H:%M:%S"))
            file_handler.setLevel(level)
            root.addHandler(file_handler)
        except OSError as e:
            if root.handlers:
                root.handlers[0].handle(
                    root.makeRecord(root.name, logging.WARNING, __file__, 0, f"日志落盘失败: {e}", (), None)
                )

    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


@app.command() if HAS_TYPER else None
def ask(
    question: str = typer.Argument(..., help="Natural language question") if HAS_TYPER else "",
    stream: bool = typer.Option(False, "--stream", help="Stream output") if HAS_TYPER else False,
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging") if HAS_TYPER else False,
) -> None:
    """Ask a question and receive an AI-generated answer."""
    _setup_logging(debug)
    settings = get_settings()
    _answer_question(question, settings, stream)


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


def _answer_question(question: str, settings, stream: bool) -> None:
    """Run agent and print answer，同时写入日志。"""
    from agent import create_unified_agent, run_agent

    log = logging.getLogger("agent.result")
    log.info("Question: %s", question)

    if HAS_TYPER:
        console.print(Panel(f"[bold]{question}[/bold]", title="Question"))

    agent = create_unified_agent()
    result = run_agent(question, agent=agent, stream=stream)

    if stream:
        answer_chunks = []
        for event in result:
            msgs = event.get("messages", [])
            for m in msgs:
                if hasattr(m, "content") and m.content:
                    tc = getattr(m, "tool_calls", None) or []
                    if not tc:
                        chunk = str(m.content)
                        answer_chunks.append(chunk)
                        print(chunk, end="", flush=True)
        print()
        answer = "".join(answer_chunks)
        if answer.strip():
            log.info("Answer:\n%s", answer)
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
                    log.info("Answer:\n%s", answer)
                    break


# ---------------------------------------------------------------------------
# Entry point (argparse fallback when typer not installed)
# ---------------------------------------------------------------------------


def _main_argparse():
    """Fallback CLI using argparse."""
    import argparse
    parser = argparse.ArgumentParser(description="Enterprise Semantic LLM Agent")
    sub = parser.add_subparsers(dest="cmd", help="Commands")

    p_ask = sub.add_parser("ask", help="Ask a question")
    p_ask.add_argument("question", nargs="?", default="", help="Question to ask")
    p_ask.add_argument("--stream", action="store_true", help="Stream output")
    p_ask.add_argument("--debug", action="store_true")

    p_interactive = sub.add_parser("interactive", help="Interactive REPL")
    p_interactive.add_argument("--debug", action="store_true")

    p_validate = sub.add_parser("validate", help="Validate YAML ontology")
    p_validate.add_argument("--debug", action="store_true")

    args = parser.parse_args()

    if args.cmd == "ask":
        ask(args.question or "有哪些类型的实体和关系？", args.stream, args.debug)
    elif args.cmd == "interactive":
        interactive(args.debug)
    elif args.cmd == "validate":
        validate(args.debug)
    else:
        parser.print_help()
        print("\n示例:")
        print('  python main.py ask "知识图谱中有哪些类型的实体和关系？"')
        print('  python main.py ask "来自上海的客户共有几位？"')
        print("  python main.py interactive")
        print("  python main.py validate")


if __name__ == "__main__":
    if HAS_TYPER:
        app()
    else:
        _main_argparse()
