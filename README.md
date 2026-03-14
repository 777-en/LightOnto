# Enterprise Semantic LLM Agent

统一智能数据代理，采用**双层数据库**架构：**PostgreSQL 语义层**（元数据、指标/维度定义、表关联规则）与**业务数据库**（如 MySQL，存放真实业务数据）。Agent 通过语义层 Schema 工具探查元数据，再对语义层或业务库执行只读 SQL，按两段式工作流回答用户问题。

## 架构

```
用户问题
   │
   ▼
┌──────────────────────────────────────────────────────────────┐
│                     LLM Agentic 层                             │
│  LLM + 语义层 Schema 工具 + 执行 SQL 工具                       │
└──────────────────────────┬────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│  工具集                                                        │
│  • list_semantic_layer_tables / get_semantic_layer_table_schema │
│  • get_<表名>_schema（探查元数据表结构）                         │
│  • get_data_from_semantic_layer（对语义层执行 SELECT）           │
│  • get_data_from_source（对业务库执行 SELECT）                   │
└──────────────────────────┬────────────────────────────────────┘
                           │
        ┌──────────────────┴──────────────────┐
        ▼                                      ▼
┌───────────────────────┐          ┌───────────────────────┐
│ 元数据库 (Semantic)    │          │ 业务库 (Business)     │
│ PostgreSQL 语义层      │          │ MySQL 等               │
│ semantic_metric,      │          │ 真实业务表与数值        │
│ physical_entity,      │          │                        │
│ edge_has_join, ...    │          │                        │
└───────────────────────┘          └───────────────────────┘
```

## 项目结构

```
├── agent/                        # LLM Agentic 模块
│   ├── agent.py                 # 统一 Agent（SQL 工具 + 语义层 Schema 工具）
│   ├── llm.py                   # LLM 工厂
│   ├── prompts.py               # 系统提示（两段式：元数据探查 → 业务查询）
│   └── semantic_layer_schema_tools.py  # 语义层表 Schema 工具
├── structured/                   # 结构化数据与查询
│   ├── semantic/                 # 本体注册 + QueryEngine
│   ├── data/                     # 数据源（MySQL / PostgreSQL）
│   ├── definitions/              # YAML 本体定义
│   └── tools.py                  # get_data_from_source, get_data_from_semantic_layer
├── scripts/                      # 语义层与数据库脚本
│   ├── create_semantic_layer.sql         # PostgreSQL 语义层建表
│   ├── insert_semantic_layer_from_ontology.sql  # 从本体灌入语义层数据
│   ├── clear_postgres.py         # 清空/截断 PostgreSQL
│   ├── run_ddl.py / run_query.py # 在容器内执行 DDL/查询
│   └── install_age_docker.sh    # 可选：Apache AGE 扩展
├── config/
│   └── settings.py               # 统一配置
├── logs/                         # 日志目录（agent.log 等）
├── main.py                       # CLI 入口（ask / interactive / validate）
├── pyproject.toml                # 项目配置（uv/pip）
├── uv.lock                       # 依赖锁文件（uv sync 生成）
└── requirements.txt              # pip 备用
```

## 双层数据库与工具

- **元数据库（PostgreSQL 语义层）**：存放数据字典、指标定义、物理表映射与关联规则（如 `semantic_metric`、`physical_entity`、`edge_has_join` 等）。Agent 通过 **语义层 Schema 工具**（`list_semantic_layer_tables`、`get_semantic_layer_table_schema`、`get_<表名>_schema`）探查表结构，通过 **`get_data_from_semantic_layer`** 对语义层执行只读 SELECT，获取公式、底表名、JOIN 条件等，**不查真实业务数值**。
- **业务库（MySQL 等）**：存放真实业务表与数据。Agent 根据 Phase 1 从语义层拿到的元数据，组装最终 SQL，通过 **`get_data_from_source`** 在业务库执行，返回真实数值。数据源与 QueryEngine 仅允许只读 SELECT，禁止写操作。

两段式工作流详见 `agent/prompts.py` 中的系统提示（Phase 1 元数据探查 → Phase 2 业务查询与回答）。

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
# - 业务库：DATASOURCE_TYPE, DATASOURCE_URL（如 MySQL）
# - 语义层（可选）：POSTGRESQL_DATASOURCE_URL，配置后启用 get_data_from_semantic_layer
# - 本体：ONTOLOGY_DEFINITIONS_PATH（YAML 定义路径，供 get_data_from_source 等使用）
```

### 3. PostgreSQL 语义层初始化（可选）

若使用语义层两段式查询，需先在 PostgreSQL 中建表并灌入元数据：

```bash
# 建表（需先有 PostgreSQL 实例，如 Docker 容器 postgres-demo）
python scripts/run_ddl.py scripts/create_semantic_layer.sql
# 从本体 YAML 灌入语义层数据
python scripts/run_ddl.py scripts/insert_semantic_layer_from_ontology.sql
```

详见 `scripts/create_semantic_layer.sql` 与 `scripts/insert_semantic_layer_from_ontology.sql`。

### 4. 使用方式

**单次提问：**

```bash
uv run python main.py ask "人民币公司存款日均余额的指标定义和 sql_snippet 是什么？"
python main.py ask "截至2024年10月15日，天津分行本外币个人消费贷款日均余额是多少？"
python main.py ask "各项存款指标的计算方法是怎样的？" --stream
```

**交互模式：**

```bash
python main.py interactive
```

每轮问题前会重新创建 Agent。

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

| 问题类型               | 建议工具链 |
|------------------------|------------|
| 语义层有哪些表？        | list_semantic_layer_tables |
| 某表有哪些字段？        | get_semantic_layer_table_schema 或 get_<表名>_schema |
| 某指标的公式 / sql_snippet？ | get_data_from_semantic_layer 查 semantic_metric 等 |
| 表之间如何 JOIN？       | get_data_from_semantic_layer 查 edge_has_join |
| 真实业务数值（如某分行某指标） | Phase 1 查语义层 → Phase 2 get_data_from_source |

## 配置说明

**LLM：**
- `LLM_PROVIDER`：LLM 提供商（openai / anthropic / deepseek）
- `LLM_MODEL`：模型名（如 `openai/gpt-4o`、`deepseek/deepseek-chat`）
- `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY`：按提供商配置对应 API Key

**业务库（Business DB）：**
- `DATASOURCE_TYPE`：数据源类型（mysql / postgresql，默认 mysql）
- `DATASOURCE_URL`：SQLAlchemy 连接 URL（如 `mysql+pymysql://user:pass@host:3306/db`）
- `ONTOLOGY_DEFINITIONS_PATH`：YAML 本体定义路径，逗号分隔（如 `structured/definitions/gonghang_ontology.yaml`）

**语义层（Semantic Layer，可选）：**
- `POSTGRESQL_DATASOURCE_URL`：PostgreSQL 连接 URL（如 `postgresql+psycopg2://user:pass@host:5432/db`）。配置后启用 `get_data_from_semantic_layer`，用于对语义层表执行只读 SELECT。

## 数据约定

**PostgreSQL 语义层：**

- 表结构见 `scripts/create_semantic_layer.sql`（点表：`semantic_term`、`physical_entity`、`semantic_dimension`、`semantic_metric`、`knowledge_evidence`、`governance_policy`、`agent_action`；边表：`edge_has_join`、`edge_computes`、`edge_belongs_to`、`edge_has_attribute` 等）。
- 示例数据由 `scripts/insert_semantic_layer_from_ontology.sql` 从本体 YAML 灌入；依赖扩展：`uuid-ossp`、`vector`。

**业务库（MySQL 等）：**

- 按 `structured/definitions/*.yaml` 定义的表结构；初始化方式见各定义与项目内 SQL 脚本。
