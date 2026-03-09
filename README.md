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
│  │      LangGraph Agent          │   │
│  │  get_ontology_schema()        │   │
│  │  execute_sql()                │   │
│  └───────────────────────────────┘   │
└──────────────┬───────────────────────┘
               │ HTTP
               ▼
┌──────────────────────────────────────┐
│         统一语义层 (FastAPI)          │
│  GET  /ontology/entities             │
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
│   ├── agent.py          # LangGraph Agent 主循环
│   ├── tools.py          # Agent 工具（调用语义层 HTTP API）
│   └── prompts.py        # SQL 生成系统提示词
├── semantic/
│   ├── api.py            # FastAPI 应用（本体查询 + 统一读取接口）
│   ├── query_engine.py   # 查询验证与路由
│   └── ontology/
│       ├── models.py     # Pydantic 本体模型（Entity / Property / Relationship）
│       ├── registry.py   # 内存本体注册表（单例）
│       └── loader.py     # 从 YAML 文件加载本体定义
├── data/
│   ├── base.py           # 抽象 DataSource 接口
│   ├── mysql.py          # MySQL 实现（SQLAlchemy）
│   └── factory.py        # DataSource 工厂（按配置实例化）
├── definitions/
│   ├── example.yaml      # 示例本体定义（零售业务域）
│   └── init_db.sql       # 建表及示例数据 SQL
├── config/
│   └── settings.py       # Pydantic Settings（读取 .env 环境变量）
├── main.py               # CLI 入口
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

```bash
mysql -u root -p < definitions/init_db.sql
```

### 4. 启动语义层 API 服务

```bash
python main.py serve
```

服务启动后访问 `http://localhost:8000/docs` 可查看交互式 API 文档。

### 5. 提问

**方式 A — 需要先启动 API 服务（推荐生产使用）：**

```bash
python main.py ask "上个月销售额最高的商品是什么？"
python main.py ask "来自上海的客户共有几位？"
python main.py ask "每个品类的商品平均价格是多少？"
```

**方式 B — 单进程独立运行（无需额外终端）：**

```bash
python main.py ask --standalone "所有已完成订单的总金额是多少？"
```

### 6. 验证本体定义

```bash
python main.py validate
```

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

| 提供商 | 示例配置 |
|--------|---------|
| OpenAI | `openai/gpt-4o` |
| Anthropic | `anthropic/claude-3-5-sonnet-20241022` |
| Azure OpenAI | `azure/gpt-4o` |
| Ollama（本地）| `ollama/llama3` |
| Google Gemini | `gemini/gemini-1.5-pro` |
