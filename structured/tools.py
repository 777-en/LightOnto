"""Tools for structured ontology — direct in-process calls."""
from __future__ import annotations

import ast
import importlib.util
import inspect
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any, get_type_hints

from langchain_core.tools import StructuredTool, tool

from config.settings import get_settings
from structured.data.factory import create_datasource
from structured.semantic.ontology.registry import get_default_registry
from structured.semantic.query_engine import QueryEngine

logger = logging.getLogger(__name__)

# Forbidden names in generated code (security)
_FORBIDDEN_NAMES = frozenset({"eval", "exec", "compile", "__import__", "globals", "locals"})
_FORBIDDEN_PATTERN = re.compile(
    r"\b(eval|exec|compile|__import__)\s*\(",
    re.IGNORECASE,
)
# QueryResult 不能直接索引，必须用 .rows；禁止 result[0] 等用法
_QUERYRESULT_INDEX_PATTERN = re.compile(
    r"\b(result|query_result|res|execute_result)\s*\[\s*\d+\s*\]",
    re.IGNORECASE,
)

# 生成代码必须包含的导入（用于校验）
_REQUIRED_IMPORTS = [
    ("config.settings", "get_settings"),
    ("structured.data.factory", "create_datasource"),
    ("structured.semantic.ontology.registry", "get_default_registry"),
    ("structured.semantic.query_engine", "QueryEngine"),
]

_CODE_GENERATION_PROMPT = """你是一个 Python 代码生成助手。根据以下本体 schema 和用户描述的业务逻辑，生成可执行的 Python 代码。

## 本体 Schema
{schema}

## 用户逻辑
{logic}
{retry_hint}

## 要求
1. 生成一个 Python 模块，必须定义函数 `run`，签名为 `def run(...) -> str`，参数根据业务逻辑确定（如 organ_code: str）。
2. 在 run 的 docstring 中，对每个参数务必写明：参数名、类型、以及**所有可取值**（若有枚举/映射时）。例如 kpi_type 必须列出全部有效值如 KpiOfDailyCompanyDepositByRMBAndForeign，不可用中文描述；organ_code 需注明是机构编码（非机构名称）。
3. 在 run 函数内使用以下导入（必须与下列完全一致）：
   - from config.settings import get_settings
   - from structured.data.factory import create_datasource
   - from structured.semantic.ontology.registry import get_default_registry
   - from structured.semantic.query_engine import QueryEngine
   - 数据源创建必须使用: settings = get_settings(); datasource = create_datasource(settings.datasource_type, settings.datasource_url)
   - 查询引擎必须使用:
    registry = get_default_registry()
    registry.load_from_files(settings.ontology_definition_files)
    datasource.connect()
    query_engine = QueryEngine(datasource=datasource, registry=registry)
   - QueryEngine 执行必须使用: query_engine.execute(sql, params) 且 params 为 dict（如 {{"key": value}}），不要用列表传参。
4. **QueryResult 用法（必须严格遵守）**：
   - query_engine.execute(sql, params) 返回 QueryResult 对象，不是 list。
   - 取行数据必须用 result.rows，取第一行用 result.rows[0]，每行是 dict 可用列名访问如 row["organ_name"]。
   - 严禁对 execute 返回值使用 result[0]、result[1] 等索引，QueryResult 不支持 __getitem__。
   - 判空必须用 if not result.rows 或 if result.row_count == 0，严禁 if not result。
   - 示例：result = query_engine.execute(sql, params); rows = result.rows; row = rows[0] if rows else None
5. 根据 schema 中的表名、列名、关系编写 SQL，通过 QueryEngine 执行。
6. 只生成 SELECT 查询，禁止 INSERT/UPDATE/DELETE。
7. 返回 JSON 字符串（使用 json.dumps，ensure_ascii=False, default=str）。
8. 模块顶部 docstring 简明描述工具用途和关键参数约束；run 的 docstring 详细列出参数及取值。
9. 只输出 Python 代码，不要输出 markdown 代码块标记或解释文字。
10. **最小化原则（必须严格遵守）**：
   - 只实现用户明确要求的计算/查询，不做任何用户未提及的额外操作。
   - 禁止添加：机构信息查询、KPI 描述查询、同业对比分析、结构分析、趋势摘要等用户未要求的逻辑。
   - 禁止假设：不使用 schema 中未定义的代理指标或映射；若 schema 无明确对应，只做用户描述的核心计算。
   - SQL 数量最小化：能用 1～2 条 SQL 完成的，不要拆成多条；避免为「辅助信息」单独查库。
   - 返回 JSON 尽量扁平，只包含用户要求的核心指标；不要嵌套 structure_analysis、comparative_analysis 等分析结构。
"""

# 重试时附加上轮错误与失败代码的最大长度（避免 prompt 过长）
_RETRY_CODE_SNIPPET_MAX_CHARS = 4000

_RETRY_HINT = """

## 上一轮生成失败，请务必根据以下信息修正后重新生成

### 错误信息
```
{error}
```

### 常见修正要点
- 若涉及 result[0]：必须改为 result.rows[0]，QueryEngine.execute 返回 QueryResult，用 .rows 取行。
- 若涉及 if not result：必须改为 if not result.rows 或 if result.row_count == 0。
- 若涉及 params 传参：必须用 dict 如 {{"key": value}}，不要用列表。
- 若涉及 ImportError/AttributeError：检查 create_datasource、QueryEngine 的用法是否与 prompt 要求一致。

### 上一轮生成的代码（供对照修正）
请根据上述错误修改下方代码中的问题，然后重新输出完整修正后的代码。
```python
{failed_code}
```
"""


def _validate_generated_code(code: str) -> None:
    """Validate generated code: syntax, forbidden constructs, required run() and imports."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise ValueError(f"Generated code has syntax error: {e}") from e

    if _FORBIDDEN_PATTERN.search(code):
        raise ValueError("Generated code contains forbidden constructs (eval/exec/compile/__import__)")

    if _QUERYRESULT_INDEX_PATTERN.search(code):
        raise ValueError(
            "Generated code must use result.rows[0] to access rows, not result[0]. "
            "QueryEngine.execute() returns QueryResult which has .rows attribute."
        )

    has_run = False
    imports_found: set[tuple[str, str]] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "run":
            has_run = True
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_NAMES:
                raise ValueError(f"Generated code uses forbidden function: {node.func.id}")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ("os", "subprocess", "sys"):
                    raise ValueError(f"Generated code imports forbidden module: {alias.name}")
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                name = alias.name if alias.name != "*" else "*"
                if name != "*":
                    imports_found.add((node.module, name))

    if not has_run:
        raise ValueError("Generated code must define a top-level function named 'run'")

    for mod, name in _REQUIRED_IMPORTS:
        if (mod, name) not in imports_found:
            raise ValueError(
                f"Generated code must contain: from {mod} import {name}. "
                "Required imports: config.settings.get_settings, structured.data.factory.create_datasource, "
                "structured.semantic.ontology.registry.get_default_registry, "
                "structured.semantic.query_engine.QueryEngine."
            )


def _ensure_tool_name_valid(tool_name: str) -> None:
    """Ensure tool_name is a valid Python identifier."""
    if not tool_name or not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", tool_name):
        raise ValueError(
            f"tool_name must be a valid Python identifier (e.g. query_sub_organs), got: {tool_name!r}"
        )


def _default_params_for_run(run_func: Any) -> dict[str, Any]:
    """Build default kwargs for run() smoke test from its signature."""
    sig = inspect.signature(run_func)
    try:
        hints = get_type_hints(run_func)
    except Exception:
        hints = {}
    defaults: dict[str, Any] = {}
    for name, param in sig.parameters.items():
        if param.kind in (inspect.Parameter.VAR_KEYWORD, inspect.Parameter.VAR_POSITIONAL):
            continue
        if param.default is not inspect.Parameter.empty:
            defaults[name] = param.default
            continue
        hint = hints.get(name)
        hint_str = str(hint) if hint else ""
        # 参数名含 date 或类型含 date 时用有效日期，便于走到 SQL 执行路径
        if "date" in name.lower() or "date" in hint_str.lower():
            defaults[name] = "2020-01-01"
        elif hint is None or "None" in hint_str:
            defaults[name] = None
        elif hint is int or "int" in hint_str:
            defaults[name] = 0
        elif hint is float or "float" in hint_str:
            defaults[name] = 0.0
        elif hint is bool or "bool" in hint_str:
            defaults[name] = False
        else:
            defaults[name] = ""  # str or unknown
    return defaults


def _execute_and_verify(code: str, tool_name: str, gen_path: Path) -> None:
    """Load generated code, execute run() with default params; raise if fails. Does NOT persist."""
    tmp_path = gen_path / f"{tool_name}_tmp.py"
    spec_name = f"structured._verify_{tool_name}"
    spec = None
    try:
        tmp_path.write_text(code, encoding="utf-8")
        spec = importlib.util.spec_from_file_location(spec_name, tmp_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("Failed to create module spec")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec_name] = mod
        try:
            spec.loader.exec_module(mod)
        except ImportError as e:
            raise ValueError(
                f"Generated code import failed: {e}. "
                "Ensure imports use: get_settings, create_datasource(datasource_type, url), "
                "get_default_registry(), QueryEngine(datasource=..., registry=...)."
            ) from e
        except (AttributeError, TypeError) as e:
            raise ValueError(
                f"Generated code load/init error: {e}. "
                "Check create_datasource(settings.datasource_type, settings.datasource_url) "
                "and QueryEngine.execute(sql, params) with params as dict."
            ) from e
        if not hasattr(mod, "run"):
            raise ValueError("Generated code has no run() function")
        run_func = getattr(mod, "run")
        kwargs = _default_params_for_run(run_func)
        try:
            result = run_func(**kwargs)
        except TypeError as e:
            raise ValueError(
                f"run() called with wrong argument types: {e}. "
                "Check parameter names and types (e.g. Enum values, date format YYYY-MM-DD)."
            ) from e
        except Exception as e:
            raise ValueError(f"run() execution failed: {type(e).__name__}: {e}") from e
        if not isinstance(result, str):
            raise ValueError(f"run() must return str, got {type(result).__name__}")
        # 校验返回若为 JSON 则格式合法
        stripped = result.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                json.loads(result)
            except json.JSONDecodeError as e:
                raise ValueError(f"run() returned invalid JSON: {e}") from e
    finally:
        tmp_path.unlink(missing_ok=True)
        sys.modules.pop(spec_name, None)


def _load_and_run_generated_tool(tool_name: str, params_json: str, gen_path: Path) -> str:
    """动态加载已生成的工具并执行，供 call_generated_tool 使用。"""
    _ensure_tool_name_valid(tool_name)
    py_file = gen_path / f"{tool_name}.py"
    if not py_file.exists():
        return f"ERROR: 工具 {tool_name} 不存在，请先使用 generate_code 生成。"
    try:
        params = json.loads(params_json) if params_json.strip() else {}
    except json.JSONDecodeError as e:
        return f"ERROR: params_json 格式无效: {e}"
    try:
        code = py_file.read_text(encoding="utf-8")
        _validate_generated_code(code)
    except ValueError as e:
        return f"ERROR: 工具 {tool_name} 校验失败: {e}"
    spec = importlib.util.spec_from_file_location(
        f"structured._call_{tool_name}",
        py_file,
    )
    if spec is None or spec.loader is None:
        return f"ERROR: 无法加载工具 {tool_name}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        sys.modules.pop(spec.name, None)
        return f"ERROR: 工具 {tool_name} 加载失败: {e}"
    if not hasattr(mod, "run"):
        sys.modules.pop(spec.name, None)
        return f"ERROR: 工具 {tool_name} 无 run() 函数"
    run_func = getattr(mod, "run")
    try:
        result = run_func(**params)
    except TypeError as e:
        return f"ERROR: 参数类型错误: {e}。请检查 params_json 中的参数名和取值是否与工具 run() 的 docstring 一致。"
    except Exception as e:
        return f"ERROR: 执行失败: {type(e).__name__}: {e}"
    if not isinstance(result, str):
        return f"ERROR: run() 应返回 str，得到 {type(result).__name__}"
    return result


def build_structured_tools() -> list:
    """Construct LangChain tools that directly call registry and query engine.

    Returns:
        A list of LangChain Tool objects (get_data_from_source, generate_code, + dynamic).
    """
    settings = get_settings()
    registry = get_default_registry()
    registry.load_from_files(settings.ontology_definition_files)

    datasource = create_datasource(
        datasource_type=settings.datasource_type,
        url=settings.datasource_url,
    )
    datasource.connect()
    query_engine = QueryEngine(datasource=datasource, registry=registry)

    # Ensure generated_tools directory exists
    gen_path = Path(settings.generated_tools_path)
    gen_path.mkdir(parents=True, exist_ok=True)

    @tool
    def get_data_from_source(sql: str, params: dict[str, Any] | None = None) -> str:
        """对结构化数据源执行只读 SQL SELECT 查询。

        Args:
            sql: 有效的 SELECT 语句（MySQL/PostgreSQL 等，取决于数据源配置）。
            params: 可选，命名参数，用于安全参数化，如 {"customer_id": 42}。

        Returns:
            JSON 字符串，包含 rows、column_names、row_count。
        """
        try:
            result = query_engine.execute(sql, params)
            rows = result.rows
            row_count = result.row_count
            if row_count > 50:
                rows = rows[:50]
                summary = f"\n[Showing first 50 of {row_count} rows]"
            else:
                summary = ""
            return (
                json.dumps(
                    {
                        "rows": rows,
                        "column_names": result.column_names,
                        "row_count": row_count,
                    },
                    ensure_ascii=False,
                    default=str,
                )
                + summary
            )
        except PermissionError as exc:
            return f"ERROR: Query failed — {exc}"
        except RuntimeError as exc:
            return f"ERROR: Query failed — {exc}"

    tools_list: list = [get_data_from_source, generate_code, call_generated_tool]

    # 可选：PostgreSQL 语义层查询工具（与 MySQL 业务数据并存）
    if getattr(settings, "postgresql_datasource_url", "") and settings.postgresql_datasource_url.strip():
        pg_datasource = create_datasource(
            datasource_type="postgresql",
            url=settings.postgresql_datasource_url.strip(),
        )
        pg_datasource.connect()
        pg_query_engine = QueryEngine(datasource=pg_datasource, registry=registry)

        @tool
        def get_data_from_semantic_layer(sql: str, params: dict[str, Any] | None = None) -> str:
            """对 PostgreSQL 语义层执行只读 SQL SELECT 查询。

            用于查询语义表、指标/维度定义等元数据。业务数据请使用 get_data_from_source（MySQL）。

            Args:
                sql: 有效的 PostgreSQL SELECT 语句。
                params: 可选，命名参数，用于安全参数化，如 {"schema_name": "public"}。

            Returns:
                JSON 字符串，包含 rows、column_names、row_count。
            """
            try:
                result = pg_query_engine.execute(sql, params)
                rows = result.rows
                row_count = result.row_count
                if row_count > 50:
                    rows = rows[:50]
                    summary = f"\n[Showing first 50 of {row_count} rows]"
                else:
                    summary = ""
                return (
                    json.dumps(
                        {
                            "rows": rows,
                            "column_names": result.column_names,
                            "row_count": row_count,
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                    + summary
                )
            except PermissionError as exc:
                return f"ERROR: Query failed — {exc}"
            except RuntimeError as exc:
                return f"ERROR: Query failed — {exc}"

        tools_list.append(get_data_from_semantic_layer)
        logger.info("PostgreSQL semantic layer tool enabled (get_data_from_semantic_layer)")

    def _generate_code_impl(logic: str, tool_name: str) -> str:
        _ensure_tool_name_valid(tool_name)
        schema_text = registry.schema.to_llm_description()
        from agent.llm import get_llm

        llm = get_llm()
        max_retries = 3
        last_error: str | None = None
        last_failed_code: str = ""

        for attempt in range(max_retries):
            retry_hint = ""
            if attempt > 0 and last_error:
                failed_snippet = last_failed_code
                if len(failed_snippet) > _RETRY_CODE_SNIPPET_MAX_CHARS:
                    failed_snippet = (
                        failed_snippet[: _RETRY_CODE_SNIPPET_MAX_CHARS]
                        + "\n\n# ... (代码已截断，请根据上述错误修正前半部分并保证整体可运行)"
                    )
                retry_hint = _RETRY_HINT.format(
                    error=last_error,
                    failed_code=failed_snippet or "# (无)",
                )
            prompt = _CODE_GENERATION_PROMPT.format(
                schema=schema_text, logic=logic, retry_hint=retry_hint
            )
            response = llm.invoke(prompt)
            code = response.content if hasattr(response, "content") else str(response)
            code = code.strip()
            if code.startswith("```python"):
                code = code[9:]
            if code.startswith("```"):
                code = code[3:]
            if code.endswith("```"):
                code = code[:-3]
            code = code.strip()
            try:
                _validate_generated_code(code)
                _execute_and_verify(code, tool_name, gen_path)
            except Exception as e:
                last_error = f"{type(e).__name__}: {e}"
                last_failed_code = code
                logger.warning("Generate attempt %d failed: %s", attempt + 1, last_error)
                if attempt == max_retries - 1:
                    return f"ERROR: 生成工具失败（已重试 {max_retries} 次）。最后一次错误：{last_error}"
                continue
            out_path = gen_path / f"{tool_name}.py"
            out_path.write_text(code, encoding="utf-8")
            logger.info("Generated tool saved to %s (attempt %d)", out_path, attempt + 1)
            run_doc = ""
            try:
                spec = importlib.util.spec_from_file_location(
                    f"structured._gen_{tool_name}", out_path
                )
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    sys.modules[spec.name] = mod
                    spec.loader.exec_module(mod)
                    if hasattr(mod, "run"):
                        run_doc = (getattr(mod.run, "__doc__", "") or "").strip()
                    sys.modules.pop(spec.name, None)
            except Exception:
                pass
            hint = ""
            if run_doc:
                hint = f"\n\n**本轮即可调用**：使用 call_generated_tool(tool_name=\"{tool_name}\", params_json=...) 传入 JSON 格式参数。参数说明：\n{run_doc}"
            return (
                f"工具已生成并保存到 {out_path}，工具名: {tool_name}。"
                f"执行验证已通过。下一轮问题将自动加载。{hint}"
            )

    @tool
    def generate_code(logic: str, tool_name: str) -> str:
        """根据用户逻辑和本体 schema 生成可复用的 Python 工具并持久化。

        生成前应先调用 get_ontology_info(info_type="structured") 获取最新 schema。
        生成后会先执行 run() 验证，通过后才落盘；若执行报错则自动重试生成（最多 3 次）。
        生成成功后，**本轮即可用 call_generated_tool 调用**；下一轮问题将自动加载到 agent 工具列表。

        Args:
            logic: 用户描述的业务逻辑，如「查询指定机构的下辖机构」。
            tool_name: 工具标识符，用于文件名和后续调用，需符合 Python 标识符，如 query_sub_organs。

        Returns:
            成功信息及保存路径。
        """
        return _generate_code_impl(logic, tool_name)

    @tool
    def call_generated_tool(tool_name: str, params_json: str = "{}") -> str:
        """动态调用已生成的工具（含 generate_code 本轮刚生成的）。

        当 generate_code 成功生成工具后，**同一轮内**即可用本工具调用，无需等待下一轮。
        下一轮问题开始时，该工具也会自动加入 agent 工具列表，可直接按工具名调用。

        Args:
            tool_name: 工具名，与 generate_code 的 tool_name 一致，如 calculate_kpi_yoy。
            params_json: JSON 格式参数字符串，如 '{"organ_code":"001","data_date":"2024-01-01"}'。
                参数名和取值需与工具的 run() docstring 一致。

        Returns:
            工具执行结果（通常为 JSON 字符串）。
        """
        return _load_and_run_generated_tool(tool_name, params_json, gen_path)

    # Dynamic load generated tools (with validation)
    for py_file in sorted(gen_path.glob("*.py")):
        if (py_file.name.startswith("_") or py_file.name == "__init__.py"
                or py_file.name.endswith("_tmp.py") or py_file.name.endswith("_failed.py")
                or "_attempt_" in py_file.name):
            continue
        module_name = py_file.stem
        try:
            code = py_file.read_text(encoding="utf-8")
            try:
                _validate_generated_code(code)
            except ValueError as e:
                logger.warning("Generated tool %s failed validation, skipping: %s", module_name, e)
                continue
            spec = importlib.util.spec_from_file_location(
                f"structured._generated_{module_name}",
                py_file,
            )
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            try:
                spec.loader.exec_module(mod)
            except Exception as e:
                logger.warning("Generated tool %s failed to load/execute, skipping: %s", module_name, e)
                sys.modules.pop(spec.name, None)
                continue
            if not hasattr(mod, "run"):
                logger.warning("Generated tool %s has no run() function, skipping", module_name)
                continue
            run_func = getattr(mod, "run")
            # 优先使用 run 的 docstring（参数与取值说明），否则用模块 docstring，保证完整加入 prompt
            run_doc = (getattr(run_func, "__doc__", "") or "").strip()
            mod_doc = (getattr(mod, "__doc__", "") or "").strip()
            description = run_doc or mod_doc or f"Generated tool: {module_name}"
            dyn_tool = StructuredTool.from_function(
                func=run_func,
                name=module_name,
                description=description,
            )
            dyn_tool._is_generated = True
            tools_list.append(dyn_tool)
            logger.info("Loaded generated tool: %s", module_name)
        except Exception as e:
            logger.warning("Failed to load generated tool %s: %s", module_name, e, exc_info=False)

    return tools_list


def build_query_only_tools() -> list:
    """仅返回「执行 SQL 查询」工具，供仅需「查库 + 语义层 schema」的 agent 使用。

    Returns:
        只包含 get_data_from_source 的列表。
    """
    settings = get_settings()
    registry = get_default_registry()
    registry.load_from_files(settings.ontology_definition_files)
    datasource = create_datasource(
        datasource_type=settings.datasource_type,
        url=settings.datasource_url,
    )
    datasource.connect()
    query_engine = QueryEngine(datasource=datasource, registry=registry)

    @tool
    def get_data_from_source(sql: str, params: dict[str, Any] | None = None) -> str:
        """对结构化数据源执行只读 SQL SELECT 查询。

        Args:
            sql: 有效的 SELECT 语句（如 PostgreSQL/MySQL 等，取决于数据源配置）。
            params: 可选，命名参数用于安全参数化，如 {"customer_id": 42}。

        Returns:
            JSON 字符串，包含 rows、column_names、row_count。
        """
        try:
            result = query_engine.execute(sql, params)
            rows = result.rows
            row_count = result.row_count
            if row_count > 50:
                rows = rows[:50]
                summary = f"\n[Showing first 50 of {row_count} rows]"
            else:
                summary = ""
            return (
                json.dumps(
                    {
                        "rows": rows,
                        "column_names": result.column_names,
                        "row_count": row_count,
                    },
                    ensure_ascii=False,
                    default=str,
                )
                + summary
            )
        except PermissionError as exc:
            return f"ERROR: Query failed — {exc}"
        except RuntimeError as exc:
            return f"ERROR: Query failed — {exc}"

    query_tools: list = [get_data_from_source]
    if getattr(settings, "postgresql_datasource_url", "") and settings.postgresql_datasource_url.strip():
        pg_datasource = create_datasource(
            datasource_type="postgresql",
            url=settings.postgresql_datasource_url.strip(),
        )
        pg_datasource.connect()
        pg_query_engine = QueryEngine(datasource=pg_datasource, registry=registry)

        @tool
        def get_data_from_semantic_layer(sql: str, params: dict[str, Any] | None = None) -> str:
            """对 PostgreSQL 语义层执行只读 SQL SELECT 查询。用于查询语义表、指标/维度定义等；业务数据请用 get_data_from_source。

            Args:
                sql: 有效的 PostgreSQL SELECT 语句。
                params: 可选，命名参数，如 {"schema_name": "public"}。

            Returns:
                JSON 字符串，包含 rows、column_names、row_count。
            """
            try:
                result = pg_query_engine.execute(sql, params)
                rows = result.rows
                row_count = result.row_count
                if row_count > 50:
                    rows = rows[:50]
                    summary = f"\n[Showing first 50 of {row_count} rows]"
                else:
                    summary = ""
                return (
                    json.dumps(
                        {
                            "rows": rows,
                            "column_names": result.column_names,
                            "row_count": row_count,
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                    + summary
                )
            except PermissionError as exc:
                return f"ERROR: Query failed — {exc}"
            except RuntimeError as exc:
                return f"ERROR: Query failed — {exc}"

        query_tools.append(get_data_from_semantic_layer)
    return query_tools
