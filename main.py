"""Enterprise Semantic LLM Agent — CLI Entry Point.

Usage:
    # Start the semantic layer API server
    python main.py serve

    # Ask a question (requires the server to be running)
    python main.py ask "上个月销售额最高的商品是什么？"

    # Ask a question in standalone mode (no separate server process needed)
    python main.py ask --standalone "哪些客户在上海？"

    # Validate ontology YAML files only
    python main.py validate
"""
from __future__ import annotations

import logging
import sys

import typer
import uvicorn
from rich.console import Console
from rich.logging import RichHandler
from rich.markdown import Markdown
from rich.panel import Panel

from config.settings import get_settings

app = typer.Typer(
    name="semantic-agent",
    help="Enterprise Semantic LLM Agent CLI",
    add_completion=False,
)
console = Console()


def _setup_logging(debug: bool = False) -> None:
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )
    # Suppress noisy third-party loggers
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


@app.command()
def serve(
    host: str = typer.Option(None, help="Host to bind (overrides settings)"),
    port: int = typer.Option(None, help="Port to bind (overrides settings)"),
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging"),
) -> None:
    """Start the Semantic Layer API server."""
    _setup_logging(debug)
    settings = get_settings()
    _host = host or settings.app_host
    _port = port or settings.app_port

    console.print(
        Panel(
            f"[bold green]Semantic Layer API[/bold green]\n"
            f"  URL: http://{_host}:{_port}\n"
            f"  Docs: http://{_host}:{_port}/docs\n"
            f"  Ontology: {settings.ontology_definitions_path}",
            title="Starting Server",
        )
    )
    uvicorn.run(
        "semantic.api:app",
        host=_host,
        port=_port,
        reload=debug,
        log_level="debug" if debug else "info",
    )


@app.command()
def ask(
    question: str = typer.Argument(..., help="Natural language question to answer"),
    standalone: bool = typer.Option(
        False,
        "--standalone",
        help="Run agent without a separate API server (in-process semantic layer)",
    ),
    semantic_url: str = typer.Option(
        "http://localhost:8000",
        "--semantic-url",
        help="URL of the running Semantic Layer API (ignored when --standalone)",
    ),
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging"),
) -> None:
    """Ask a business question and receive an AI-generated answer."""
    _setup_logging(debug)
    settings = get_settings()

    if standalone:
        _run_standalone(question, settings)
    else:
        _run_remote(question, semantic_url, settings)


@app.command()
def validate(
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging"),
) -> None:
    """Validate ontology YAML definition files and print a summary."""
    _setup_logging(debug)
    settings = get_settings()

    from semantic.ontology.loader import load_ontology_from_files

    try:
        schema = load_ontology_from_files(settings.ontology_definition_files)
        console.print(f"[bold green]✓ Ontology valid[/bold green] — {len(schema.entities)} entities loaded")
        for entity in schema.entities:
            console.print(
                f"  [cyan]{entity.name}[/cyan] → table=[yellow]{entity.table}[/yellow] "
                f"({len(entity.properties)} props, {len(entity.relationships)} rels)"
            )
    except Exception as exc:
        console.print(f"[bold red]✗ Validation failed:[/bold red] {exc}")
        raise typer.Exit(1)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _run_standalone(question: str, settings) -> None:
    """Run the agent in-process without requiring a running API server."""
    from data.factory import create_datasource
    from semantic.ontology.registry import OntologyRegistry
    from semantic.query_engine import QueryEngine
    from semantic.api import _state  # reuse app state container

    # Bootstrap semantic layer in-process
    registry = OntologyRegistry()
    registry.load_from_files(settings.ontology_definition_files)
    _state.registry = registry

    datasource = create_datasource(
        datasource_type=settings.datasource_type,
        url=settings.datasource_url,
    )
    datasource.connect()
    _state.query_engine = QueryEngine(datasource=datasource, registry=registry)

    # Start a local FastAPI server in a background thread so the agent's
    # HTTP tools can connect to it without needing a separate process.
    import threading
    import time

    import uvicorn
    from semantic.api import app as semantic_app

    local_port = 18765
    server_config = uvicorn.Config(semantic_app, host="127.0.0.1", port=local_port, log_level="error")
    server = uvicorn.Server(server_config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.5)  # Wait for server to be ready

    try:
        _answer_question(question, f"http://127.0.0.1:{local_port}", settings)
    finally:
        server.should_exit = True
        datasource.disconnect()


def _run_remote(question: str, semantic_url: str, settings) -> None:
    """Run the agent against a separately running Semantic Layer API."""
    _answer_question(question, semantic_url, settings)


def _answer_question(question: str, semantic_url: str, settings) -> None:
    from agentic.agent import SemanticAgent

    console.print(Panel(f"[bold]{question}[/bold]", title="Question"))

    agent = SemanticAgent(
        llm_model=settings.llm_model,
        semantic_layer_url=semantic_url,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
    )

    with console.status("[bold green]Thinking…[/bold green]", spinner="dots"):
        answer = agent.ask(question)

    console.print(Panel(Markdown(answer), title="Answer", border_style="green"))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app()
