# Enterprise Semantic LLM Agent

统一智能数据代理，同时支持**非结构化本体**（Neo4j 知识图谱 + Elasticsearch 文档）与**结构化本体**（MySQL + 语义层），根据用户问题自动选择并调用相应工具。

## 架构

```
用户问题
   │
   ▼
┌──────────────────────────────────────────────────────────────┐
│                     LLM Agentic 层                             │
│  LLM + 统一工具集（根据配置动态注册）                              │
└──────────────────────────┬────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                    统一语义层（Semantic）                        │
│  ┌─────────────────────┐    ┌─────────────────────┐         │
│  │ unstructured/       │    │ structured/         │         │
│  │ 非结构化本体          │    │ 结构化本体           │         │
│  │ • query_ontology    │    │ • get_ontology_     │         │
│  │ • query_neo4j       │    │   schema            │         │
│  │ • query_es_*        │    │ • execute_sql       │         │
│  │ Neo4j + ES +        │    │ DataSource +        │         │
│  │ ontology.json       │    │ QueryEngine + YAML  │         │
│  └──────────┬──────────┘    └──────────┬──────────┘         │
└─────────────┼──────────────────────────┼────────────────────┘
              │                          │
       Neo4j / ES 服务             MySQL 等结构化库
```

## 项目结构

```
├── agent/                  # LLM Agentic 模块
│   ├── agent.py           # 统一 Agent 创建与运行
│   ├── llm.py             # LLM 工厂
│   └── prompts.py         # 融合系统提示
├── unstructured/          # 非结构化本体
│   ├── tools.py           # Neo4j、ES、JSON 本体工具
│   └── ontology_example.json
├── structured/            # 结构化本体
│   ├── semantic/          # 本体注册 + QueryEngine
│   ├── data/              # MySQL 数据源
│   ├── definitions/       # YAML 本体
│   └── tools.py           # get_ontology_schema, execute_sql
├── config/
│   └── settings.py       # 统一配置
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
| **本体 schema** | 本地 JSON 文件 | `query_ontology` 通过 `settings.ontology_path` 读取 `ontology_example.json`，在进程内解析并返回节点类型、关系类型等；无远程调用。 |
| **图数据查询** | Neo4j | `query_neo4j` / `query_neo4j_by_example` 使用官方 `neo4j` 驱动（`GraphDatabase.driver`），通过 `NEO4J_URI` 与认证建立连接；只读 Cypher 经 `session.run()` 执行，结果序列化为 JSON 返回。 |
| **文档与原文** | Elasticsearch | `query_es_chunks`、`query_es_hyperedges`、`search_es_chunks_by_text` 使用官方 `elasticsearch` 客户端，通过 `ES_HOST`（及可选的 `ES_USER`/`ES_PASSWORD`）连接；对 `document_report`、`hyperedges` 等索引执行 `search` API（terms/match 等），只读 `_source` 指定字段并返回。 |

整体上：**本体**来自本地 JSON，**图与文档**分别由 Neo4j 驱动和 ES 客户端直连对应服务，无经语义层或中间查询引擎，工具内一次调用即完成「请求 → 数据源 → 结果」闭环。

### 结构化本体（structured/）

| 能力 | 底层数据源 | 访问与实现方式 |
|------|------------|----------------|
| **本体 schema** | YAML 定义文件 | `get_ontology_schema` 不直接读文件；启动时由 `OntologyRegistry.load_from_files(ontology_definition_files)` 将 `definitions/*.yaml` 加载为内存中的 `OntologySchema`，工具仅返回 `registry.schema.to_llm_description()`，无运行时数据库访问。 |
| **业务数据查询** | MySQL（或可扩展的 PostgreSQL 等） | 数据源由 `create_datasource(datasource_type, datasource_url)` 工厂创建（当前实现为 `MySQLDataSource`，基于 SQLAlchemy 连接池）。`execute_sql` 将用户/生成的 SQL 交给 `QueryEngine.execute(sql, params)`：先做只读校验（禁止 INSERT/UPDATE/DELETE 等），再调用 `datasource.execute(sql, params)`，返回 `QueryResult`（rows + column_names + row_count），序列化为 JSON 给 Agent。 |

即：**本体**由 YAML 在启动时加载到语义层内存；**业务数据**经「DataSource 抽象 → 具体实现（如 MySQL）→ QueryEngine 校验 → 执行」访问，所有写操作在 QueryEngine 层被拒绝，保证只读。

### 小结

- **非结构化**：本地 JSON + Neo4j 驱动 + ES 客户端，工具直连各数据源，无中间语义层。
- **结构化**：YAML 本体进内存语义层（OntologyRegistry），业务数据经 DataSource + QueryEngine 统一只读访问（当前为 MySQL）；扩展新数据库类型只需实现 `DataSource` 并在工厂中注册。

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
# - LLM_PROVIDER, LLM_MODEL, OPENAI_API_KEY 或 DEEPSEEK_API_KEY
# - 非结构化：NEO4J_URI, NEO4J_PASSWORD, ES_HOST（若使用）
# - 结构化：DATASOURCE_URL, ONTOLOGY_DEFINITIONS_PATH（若使用）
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

**校验 YAML 本体：**

```bash
python main.py validate
```

## 示例问题

| 问题类型           | 建议工具链                          |
|--------------------|-------------------------------------|
| 有哪些实体/关系？   | query_ontology / get_ontology_schema |
| 某人工作过的公司？ | query_ontology → query_neo4j         |
| 某 chunk 的原文？  | query_es_chunks                     |
| 包含某关键词的原文？| search_es_chunks_by_text            |
| 销售额统计、客户数？| get_ontology_schema → execute_sql   |

## 配置说明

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
