# 双本体智能 Data Agent

基于 LangGraph 的统一智能数据代理，同时支持**非结构化本体**（Neo4j 知识图谱 + Elasticsearch 文档）与**结构化本体**（MySQL + 语义层），根据用户问题自动选择并调用相应工具。

## 架构

```
用户问题
   │
   ▼
┌──────────────────────────────────────────────────────────────┐
│                    公共 Agent 层 (LangGraph)                   │
│  LLM + 统一工具集（根据配置动态注册）                              │
└──────────────┬─────────────────────────────┬─────────────────┘
               │                             │
     ┌─────────▼─────────┐         ┌────────▼──────────┐
     │ unstructured/     │         │ structured/       │
     │ 非结构化本体        │         │ 结构化本体         │
     │                   │         │                   │
     │ • query_ontology  │         │ • get_ontology_   │
     │ • query_neo4j     │         │   schema          │
     │ • query_es_*      │         │ • execute_sql     │
     │                   │         │                   │
     │ Neo4j + ES +      │         │ 语义层 FastAPI →   │
     │ ontology.json    │         │ MySQL + YAML      │
     └──────────────────┘         └───────────────────┘
```

## 项目结构

```
├── agent/                  # 公共 Agent 模块
│   ├── agent.py           # 统一 Agent 创建与运行
│   ├── llm.py             # LLM 工厂
│   └── prompts.py         # 融合系统提示
├── unstructured/          # 非结构化本体
│   ├── tools.py           # Neo4j、ES、JSON 本体工具
│   └── ontology_example.json
├── structured/            # 结构化本体
│   ├── semantic/          # 语义层 (FastAPI)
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

**单次提问（需先启动语义层，或使用 --standalone）：**

```bash
uv run python main.py ask "知识图谱中有哪些类型的实体和关系？"
python main.py ask --standalone "来自上海的客户共有几位？"
python main.py ask "每个品类的商品平均价格是多少？" --stream
```

**交互模式：**

```bash
python main.py interactive
```

**启动语义层 API（结构化本体）：**

```bash
python main.py serve
# 访问 http://localhost:8000/docs 查看 API 文档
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
