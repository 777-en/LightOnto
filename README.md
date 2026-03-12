# Enterprise Semantic LLM Agent

统一智能数据代理，同时支持**非结构化本体**（Neo4j 知识图谱 + Elasticsearch 文档）与**结构化本体**（MySQL + 语义层），根据用户问题自动选择并调用相应工具。支持通过 `generate_code` 动态生成可复用 Python 工具并持久化。

## 架构

```
用户问题
   │
   ▼
┌──────────────────────────────────────────────────────────────┐
│                     LLM Agentic 层                             │
│  LLM + 统一工具集（根据配置动态注册 + 动态加载生成工具）            │
└──────────────────────────┬────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                    统一语义层（Semantic）                        │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │ 公共：get_ontology_info（info_type=structured/unstructured）   │  │
│  └────────────────────────────────────────────────────────────┘  │
│  ┌─────────────────────┐    ┌─────────────────────────────┐  │
│  │ unstructured/       │    │ structured/                  │  │
│  │ 非结构化本体          │    │ 结构化本体                   │  │
│  │ • query_neo4j      │    │ • get_data_from_source       │  │
│  │ • query_es_*       │    │ • generate_code（生成工具）   │  │
│  │ Neo4j + ES +       │    │ • call_generated_tool        │  │
│  │ ontology.json      │    │ • 动态加载 generated_tools/  │  │
│  └──────────┬─────────┘    └──────────────┬──────────────┘  │
└─────────────┼──────────────────────────────┼────────────────┘
              │                               │
       Neo4j / ES 服务                  MySQL 等结构化库
```

## 项目结构

```
├── agent/                  # LLM Agentic 模块
│   ├── agent.py           # 统一 Agent 创建与运行
│   ├── llm.py             # LLM 工厂
│   └── prompts.py         # 融合系统提示
├── unstructured/          # 非结构化本体
│   ├── tools.py           # Neo4j、ES、JSON 本体工具
│   ├── ontology_example.json
│   └── ontology_report.json
├── structured/             # 结构化本体
│   ├── semantic/          # 本体注册 + QueryEngine
│   ├── data/              # MySQL 数据源
│   ├── definitions/       # YAML 本体定义
│   ├── generated_tools/   # LLM 生成的 Python 工具（generate_code 持久化）
│   └── tools.py           # get_data_from_source, generate_code, call_generated_tool
├── config/
│   └── settings.py       # 统一配置
├── logs/                  # 日志目录（agent.log 等）
├── main.py                # CLI 入口
├── pyproject.toml         # 项目配置（uv/pip）
├── uv.lock                # 依赖锁文件（uv sync 生成）
└── requirements.txt       # pip 备用
```

## 查询时数据源访问与实现

LLM Agentic 层根据用户问题选择工具；工具调用后，**非结构化**与**结构化**两条链路在底层对数据源的访问方式不同，如下所述。

### 非结构化本体（unstructured/）

| 能力 | 底层数据源 | 访问与实现方式 |
|------|------------|----------------|
| **本体 schema** | 本地 JSON 文件 | `get_ontology_info(info_type="unstructured")` 通过 `settings.ontology_path` 读取 JSON 本体（默认 `unstructured/ontology_example.json`），在进程内解析并返回节点类型、关系类型等；无远程调用。 |
| **图数据查询** | Neo4j | `query_neo4j` 使用官方 `neo4j` 驱动（`GraphDatabase.driver`），通过 `NEO4J_URI` 与认证建立连接；只读 Cypher 经 `session.run()` 执行，结果序列化为 JSON 返回。 |
| **文档与原文** | Elasticsearch | `query_es_chunks`、`query_es_hyperedges`、`search_es_chunks_by_text` 使用官方 `elasticsearch` 客户端，通过 `ES_HOST`（及可选的 `ES_USER`/`ES_PASSWORD`）连接；对 `document_report`、`hyperedges` 等索引执行 `search` API（terms/match 等），只读 `_source` 指定字段并返回。 |



### 结构化本体（structured/）

| 能力 | 底层数据源 | 访问与实现方式 |
|------|------------|----------------|
| **本体 schema** | YAML 定义文件 | `get_ontology_info(info_type="structured")` 不直接读文件；由 `OntologyRegistry.load_from_files(ontology_definition_files)` 将 `definitions/*.yaml` 加载为内存中的 `OntologySchema`，工具返回 `registry.schema.to_llm_description()`，无运行时数据库访问。 |
| **业务数据查询** | MySQL（或可扩展的 PostgreSQL 等） | 数据源由 `create_datasource(datasource_type, datasource_url)` 工厂创建（当前实现为 `MySQLDataSource`，基于 SQLAlchemy 连接池）。`get_data_from_source` 将用户/生成的 SQL 交给 `QueryEngine.execute(sql, params)`：先做只读校验（禁止 INSERT/UPDATE/DELETE 等），再调用 `datasource.execute(sql, params)`，返回 `QueryResult`（rows + column_names + row_count），序列化为 JSON 给 Agent。 |
| **动态生成工具** | 本地 Python 文件 | `generate_code` 根据用户逻辑和本体 schema 调用 LLM 生成 Python 代码，定义 `run(...) -> str`，经语法/安全校验及 `run()` 烟雾测试后持久化到 `generated_tools/`。`call_generated_tool` 动态加载并执行已生成工具。Agent 启动时自动扫描 `generated_tools/*.py` 并注册为工具，下一轮问题即可直接调用。 |

即：**本体**由 YAML 在启动时加载到语义层内存；**业务数据**经「DataSource 抽象 → 具体实现（如 MySQL）→ QueryEngine 校验 → 执行」访问，所有写操作在 QueryEngine 层被拒绝，保证只读；**生成工具**持久化后可在同一轮通过 `call_generated_tool` 调用，下一轮自动加载到工具列表。

### 小结

- **非结构化**：本地 JSON + Neo4j 驱动 + ES 客户端，工具直连各数据源。
- **结构化**：YAML 本体进内存语义层（OntologyRegistry），业务数据经 DataSource + QueryEngine 统一只读访问（当前为 MySQL）；支持 `generate_code` 动态生成可复用工具并持久化，扩展新数据库类型只需实现 `DataSource` 并在工厂中注册。

## 快速开始

### 1. 安装依赖

**使用 uv（推荐）：**

```bash
# 安装 uv: curl -LsSf https://astral.sh/uv/install.sh | sh
uv sync
```

**或使用 pip：**

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，至少填写：
# - LLM：LLM_PROVIDER, LLM_MODEL, 及对应 API Key（OPENAI_API_KEY / DEEPSEEK_API_KEY 等）
# - 非结构化（若启用）：NEO4J_URI, NEO4J_PASSWORD, ES_HOST
# - 结构化（若启用）：DATASOURCE_URL, ONTOLOGY_DEFINITIONS_PATH
```

### 3. 使用方式

**单次提问：**

```bash
uv run python main.py ask "知识图谱中有哪些类型的实体和关系？"
python main.py ask "来自上海的客户共有几位？"
python main.py ask "截至2024年10月15日，中国工商银行天津分行本外币个人消费贷款日均余额是多少？"
python main.py ask "'各项存款'指标的计算方法是怎样的？"
python main.py ask "每个品类的商品平均价格是多少？" --stream
```

**交互模式：**

```bash
python main.py interactive
```

交互模式下，每轮问题前会重新创建 Agent，以加载 `generate_code` 新生成的工具，使上一轮生成的工具在下一轮即可直接调用。

**校验 YAML 本体：**

```bash
python main.py validate
```

**调试模式**（`--debug` 可附加于上述命令，输出 DEBUG 日志）：

```bash
python main.py ask "你的问题" --debug
python main.py interactive --debug
```

## 示例问题

| 问题类型           | 建议工具链                          |
|--------------------|-------------------------------------|
| 有哪些实体/关系？   | get_ontology_info                    |
| 某人工作过的公司？ | get_ontology_info → query_neo4j     |
| 某 chunk 的原文？  | query_es_chunks                     |
| 包含某关键词的原文？| search_es_chunks_by_text            |
| 销售额统计、客户数？| get_ontology_info → get_data_from_source |
| 创建可复用工具？   | get_ontology_info → generate_code → call_generated_tool |
| 调用已生成工具？   | 直接调用工具名（如 calculate_total_deposits）或 call_generated_tool |

## 配置说明

**LLM：**
- `LLM_PROVIDER`：LLM 提供商（openai / anthropic / deepseek）
- `LLM_MODEL`：模型名（如 `openai/gpt-4o`、`deepseek/deepseek-chat`）
- `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY`：按提供商配置对应 API Key

**非结构化：**
- `ONTOLOGY_PATH`：JSON 本体路径（默认 `unstructured/ontology_example.json`）
- `NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD`：Neo4j 连接
- `ES_HOST`、`ES_USER`、`ES_PASSWORD`：Elasticsearch 连接
- `ES_INDEX_DOCUMENTS`、`ES_INDEX_HYPEREDGES`：ES 索引名

**结构化：**
- `DATASOURCE_TYPE`：数据源类型（mysql / postgresql，默认 mysql）
- `DATASOURCE_URL`：SQLAlchemy 连接 URL（如 `mysql+pymysql://user:pass@host:3306/db`）
- `ONTOLOGY_DEFINITIONS_PATH`：YAML 本体定义路径，逗号分隔（如 `structured/definitions/gonghang_ontology.yaml`）
- `GENERATED_TOOLS_PATH`：生成工具持久化目录（默认 `structured/generated_tools`）

**功能开关：**
- `ENABLE_UNSTRUCTURED`：启用非结构化工具（默认 true）
- `ENABLE_STRUCTURED`：启用结构化工具（默认 true）
- 若仅部署一种数据源，可关闭另一种以减少无效工具

## 数据约定

**非结构化：**

- ES `document_report`：字段 `chunk_id`, `text`
- ES `hyperedges`：字段 `chunk_id`, `uuids`
- Neo4j：节点/关系按 ontology JSON 中的 `type_def` 作为标签

**结构化：**

- MySQL：按 `structured/definitions/*.yaml` 定义的表结构
- 初始化：`mysql -u root -p < structured/definitions/init_db.sql`
- 生成工具：`structured/generated_tools/*.py`，每个模块需定义 `run(...) -> str`，经校验后由 Agent 动态加载
