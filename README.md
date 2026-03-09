# Enterprise Semantic LLM Agent

基于三层架构的企业智能数据问答系统：**LLM Agentic 层** → **统一语义层** → **结构化数据层**。

## 架构概览

```
用户问题
   │
   ▼
┌──────────────────────────────────────┐
│           LLM Agentic 层             │
│  ┌───────────────────────────────┐   │
│  │  ReAct Agent (LiteLLM)        │   │
│  │  get_ontology_schema()        │   │
│  │  execute_sql()                │   │
│  └───────────────────────────────┘   │
└──────────────┬───────────────────────┘
               │ HTTP
               ▼
┌──────────────────────────────────────┐
│         统一语义层 (FastAPI)          │
│  GET  /ontology/entities             │
│  GET  /ontology/entities/{name}      │
│  GET  /ontology/schema               │
│  GET  /ontology/schema/text          │
│  POST /query                         │
│                                      │
│  OntologyRegistry ← YAML Loader      │
│  QueryEngine → DataSource            │
└──────────────┬───────────────────────┘
               │ SQLAlchemy
               ▼
┌──────────────────────────────────────┐
│         结构化数据层                  │
│  MySQL（可扩展为 PostgreSQL 等）       │
└──────────────────────────────────────┘
```

## 项目结构

```
demo260309/
├── agentic/
│   ├── agent.py          # ReAct Agent 主循环（LiteLLM + LangChain 消息/工具）
│   ├── tools.py          # Agent 工具（get_ontology_schema / execute_sql，调用语义层 HTTP API）
│   └── prompts.py        # SQL 生成系统提示词
├── semantic/
│   ├── api.py            # FastAPI 应用（本体查询 + 统一读取接口）
│   ├── query_engine.py   # 查询验证与路由（只读 SELECT）
│   └── ontology/
│       ├── models.py     # Pydantic 本体模型（Entity / Property / Relationship）
│       ├── registry.py   # 内存本体注册表
│       └── loader.py     # 从 YAML 文件加载本体定义（支持多文件合并）
├── data/
│   ├── base.py           # 抽象 DataSource 接口
│   ├── mysql.py          # MySQL 实现（SQLAlchemy）
│   └── factory.py        # DataSource 工厂（按配置实例化）
├── definitions/
│   ├── example.yaml      # 示例本体定义（零售业务域）
│   ├── gonghang_ontology.yaml  # 工行领域本体示例（机构、指标、客户、产品等）
│   └── init_db.sql       # 建表及示例数据 SQL
├── scripts/
│   ├── run_sql_folder.py # 批量执行指定目录下 .sql 文件（可用于初始化或迁移）
│   └── fix_mysql_collation.sql  # MySQL 排序规则统一脚本
├── config/
│   └── settings.py       # Pydantic Settings（读取 .env 环境变量）
├── main.py               # CLI 入口（serve / ask / validate）
├── requirements.txt
└── .env.example
```

## 快速开始

### 1. 安装依赖

```bash
cd demo260309
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`，至少填写以下配置：

```dotenv
# LLM（选择你使用的提供商）
LLM_MODEL=openai/gpt-4o
OPENAI_API_KEY=sk-...

# MySQL 连接（使用 127.0.0.1 走 TCP，避免 socket 连接错误）
DATASOURCE_URL=mysql+pymysql://root:password@127.0.0.1:3306/demo
```

### 3. 初始化数据库

使用单文件：

```bash
mysql -u root -p < definitions/init_db.sql
```

或使用脚本批量执行 `definitions` 目录下所有 `.sql` 文件（需先安装 `pymysql`）：

```bash
python scripts/run_sql_folder.py definitions --url "mysql+pymysql://root:password@127.0.0.1:3306/demo"
# 或: python scripts/run_sql_folder.py definitions -h 127.0.0.1 -u root -p
```

### 4. 启动语义层 API 服务

```bash
python main.py serve
```

可选参数：`--host`、`--port`、`--debug`（开启调试日志与热重载）。服务启动后访问 `http://localhost:8000/docs` 可查看交互式 API 文档。

### 5. 提问

**方式 A — 需要先启动 API 服务（推荐生产使用）：**

```bash
python main.py ask "上个月销售额最高的商品是什么？"
python main.py ask "来自上海的客户共有几位？"
python main.py ask "每个品类的商品平均价格是多少？"
```

若语义层不在本机 8000 端口，可指定 `--semantic-url`：

```bash
python main.py ask --semantic-url http://other-host:8000 "你的问题"
```

**方式 B — 单进程独立运行（无需额外终端）：**

```bash
python main.py ask --standalone "所有已完成订单的总金额是多少？"
```

standalone 模式下会在进程内启动语义层并临时监听端口，无需单独开终端跑 `serve`。

### 6. 验证本体定义

校验 `ONTOLOGY_DEFINITIONS_PATH` 中的 YAML 是否合法并打印实体摘要：

```bash
python main.py validate
```

可选加 `--debug` 查看详细日志。

## 本体定义格式

在 `definitions/` 目录下以 YAML 文件定义业务实体：

```yaml
version: "1.0"
description: "零售业务域本体"

entities:
  - name: Order
    description: "客户订单"
    table: orders                   # 对应数据库表名
    properties:
      - name: id
        type: integer
        primary_key: true
      - name: customer_id
        type: integer
        description: "关联客户 ID"
      - name: status
        type: string
        description: "订单状态：pending / paid / shipped / completed / cancelled"
      - name: total_amount
        type: decimal
    relationships:
      - target: Customer
        type: many_to_one
        join_on: "orders.customer_id = customers.id"
```

- 属性默认与表列同名；若列名与语义名不同，可用 `column: 实际列名`（如 `gonghang_ontology.yaml` 中的用法）。
- 多实体、多文件会合并为同一本体（loader 支持多文件合并）。

多个 YAML 文件可通过逗号分隔配置：

```dotenv
ONTOLOGY_DEFINITIONS_PATH=definitions/customers.yaml,definitions/products.yaml
```

## 扩展数据源

1. 在 `data/` 下新建实现文件（如 `postgresql.py`），继承 `DataSource` 抽象基类：

```python
from data.base import DataSource, QueryResult, TableSchema

class PostgreSQLDataSource(DataSource):
    def connect(self): ...
    def disconnect(self): ...
    def execute(self, query, params=None): ...
    def get_table_names(self): ...
    def get_table_schema(self, table_name): ...
```

2. 在 `data/factory.py` 的 `create_datasource()` 中注册新类型：

```python
if datasource_type == "postgresql":
    from .postgresql import PostgreSQLDataSource
    return PostgreSQLDataSource(url=url, **kwargs)
```

3. 将 `.env` 中的 `DATASOURCE_TYPE` 改为 `postgresql`。

## MySQL 排序规则错误 (1267)

若出现 `Illegal mix of collations (utf8mb4_general_ci,IMPLICIT) and (utf8mb4_0900_ai_ci,IMPLICIT)`：

- 连接层已自动设置 `SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci`，可缓解字面量与列比较的情况。
- 若 SQL 中比较的是**不同表的两列**（如 JOIN），需在库表层面统一排序规则。在目标库下执行：

```bash
mysql -u user -p your_database < scripts/fix_mysql_collation.sql
```

或在 MySQL 里先 `USE your_database;` 再执行 `scripts/fix_mysql_collation.sql` 中的语句。脚本会将当前库及所有表转为 `utf8mb4_unicode_ci`。

## 语义层 API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/ontology/entities` | 列出所有本体实体 |
| GET | `/ontology/entities/{name}` | 获取指定实体详情 |
| GET | `/ontology/schema` | 获取完整本体（结构化 JSON）|
| GET | `/ontology/schema/text` | 获取 LLM prompt 友好的文本格式本体 |
| POST | `/query` | 执行只读 SQL 查询 |

## 支持的 LLM

通过 `litellm` 统一适配，`LLM_MODEL` 环境变量格式为 `provider/model-name`：

| 提供商 | 示例配置 | 环境变量 |
|--------|---------|----------|
| OpenAI | `openai/gpt-4o` | `OPENAI_API_KEY` |
| Anthropic | `anthropic/claude-3-5-sonnet-20241022` | `ANTHROPIC_API_KEY` |
| **DeepSeek** | `deepseek/deepseek-chat`、`deepseek/deepseek-coder`、`deepseek/deepseek-reasoner` | `DEEPSEEK_API_KEY` |
| Azure OpenAI | `azure/gpt-4o` | Azure 相关变量 |
| Ollama（本地）| `ollama/llama3` | 无需 API Key |
| Google Gemini | `gemini/gemini-1.5-pro` | `GEMINI_API_KEY` |
