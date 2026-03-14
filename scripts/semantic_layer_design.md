# 语义层设计说明

本文档基于 `create_semantic_layer.sql` 描述企业级语义层的表结构、实体关系与设计意图，供 Agent 与下游系统理解与消费。

---

## 一、概述

语义层将**业务语言**（术语、指标、维度）与**物理存储**（库表、列）建立映射，并辅以**知识证据**、**治理策略**与**动作定义**，使大模型能够：

- 将自然语言问题转化为正确的 SQL
- 在多义词、多表场景下限定上下文
- 遵守脱敏、过滤等治理规则
- 按场景召回相关文档与金标准 SQL

整体采用 **点表（Node）+ 边表（Edge）** 的图式设计：点表表示核心业务实体，边表表示实体间关系，便于扩展与图遍历。

---

## 二、依赖与扩展

- **uuid-ossp**：为各主键生成 UUID
- **vector**：为 `knowledge_evidence` 的 `embedding` 提供向量类型与相似度检索（如 HNSW）

---

## 三、点表（Node Tables）— 核心业务实体

### 3.1 semantic_term（业务术语）

统一企业“黑话”与高度抽象的业务实体，供 Agent 做意图识别与上下文限定。

| 字段 | 类型 | 说明 |
|------|------|------|
| term_id | UUID | 主键 |
| name | VARCHAR(255) | 术语名称，唯一 |
| domain | VARCHAR(100) | 所属业务域（如 Finance、Growth），用于多义词消歧 |
| synonyms | TEXT[] | 同义词（如 GMV、流水、交易总额），扩展识别能力 |
| llm_context | TEXT | 给大模型的说明与使用指引 |
| status | VARCHAR(20) | 状态，默认 Active |

---

### 3.2 physical_entity（物理实体）

描述数据在数仓中的物理位置（表或视图），是生成 FROM/JOIN 的基础。

| 字段 | 类型 | 说明 |
|------|------|------|
| entity_id | UUID | 主键 |
| entity_type | VARCHAR(50) | PhysicalTable / VirtualView |
| database_name | VARCHAR(100) | 物理库名 |
| schema_name | VARCHAR(100) | 物理模式名 |
| table_name | VARCHAR(100) | 物理表名 |
| layer | VARCHAR(50) | 数仓分层：ODS / DWD / DWS / ADS，指导优先使用加工层 |
| llm_context | TEXT | 给大模型的说明 |
| status | VARCHAR(20) | 状态 |

约束：`(database_name, schema_name, table_name)` 唯一。

---

### 3.3 semantic_dimension（业务维度）

描述业务实体的可分析属性，并映射到物理列，用于 SELECT/WHERE/GROUP BY。

| 字段 | 类型 | 说明 |
|------|------|------|
| dimension_id | UUID | 主键 |
| name | VARCHAR(255) | 维度名称 |
| physical_column | VARCHAR(100) | 底层物理列名，Agent 写 SQL 时直接使用 |
| data_type | VARCHAR(50) | 数据类型（如 VARCHAR、INT、TIMESTAMP），影响引号与函数使用 |
| is_primary_key | BOOLEAN | 是否主键，是否适合 GROUP BY / DISTINCT |
| llm_context | TEXT | 给大模型的说明 |
| status | VARCHAR(20) | 状态 |

维度通过边表 **belongs_to** 归属到 **physical_entity**。

---

### 3.4 semantic_metric（业务指标）

承载指标的计算逻辑与口径，供 Agent 生成聚合表达式。

| 字段 | 类型 | 说明 |
|------|------|------|
| metric_id | UUID | 主键 |
| name | VARCHAR(255) | 指标名称，唯一 |
| calculation_formula | TEXT | 人类可读公式/伪代码（如 订单总额 - 退款总额） |
| sql_snippet | TEXT | 实际 SQL 片段（如 SUM(amount) - SUM(refund_amount)） |
| unit | VARCHAR(50) | 单位（元、人、次等），用于结果展示 |
| supported_grains | TEXT[] | 支持的下钻粒度（如 day、city、user），避免非法 GROUP BY |
| llm_context | TEXT | 给大模型的说明 |
| status | VARCHAR(20) | 状态 |

指标通过边表 **computes** 与 **physical_entity** 关联。

---

### 3.5 knowledge_evidence（知识证据）

非结构化业务知识（金标准 SQL、会议纪要、规则等），支持向量召回与实体关联。

| 字段 | 类型 | 说明 |
|------|------|------|
| evidence_id | UUID | 主键 |
| name | VARCHAR(255) | 证据标题 |
| evidence_type | VARCHAR(50) | Golden_SQL / Meeting_Note / Wiki_Rule |
| raw_text | TEXT | 原始文本 |
| confidence_score | INT | 置信度 0–100，用于召回排序 |
| llm_context | TEXT | 提炼后喂给大模型的片段 |
| embedding | vector(1536) | 向量，用于相似度检索 |
| related_entities | UUID[] | 关联实体 ID 列表 |
| status | VARCHAR(20) | 状态 |

索引：`embedding` 上建立 HNSW 向量索引（cosine），支持毫秒级相似度召回。

---

### 3.6 governance_policy（治理策略）

定义脱敏、过滤、屏蔽等规则，供 Agent 改写 SQL 或拦截请求。

| 字段 | 类型 | 说明 |
|------|------|------|
| policy_id | UUID | 主键 |
| name | VARCHAR(255) | 策略名称 |
| policy_level | VARCHAR(50) | Row / Column / Table |
| enforcement_type | VARCHAR(50) | Masking / Filtering / Block |
| rule_definition | TEXT | 具体规则（如手机号替换为星号），用于 SQL 改写 |
| llm_context | TEXT | 给大模型的说明 |
| status | VARCHAR(20) | 状态 |

策略通过边表 **restricts** 作用到实体/维度/动作。

---

### 3.7 agent_action（动作与工具）

定义可调用的系统动作（查询、分析、报告等），对应 API 与参数规范。

| 字段 | 类型 | 说明 |
|------|------|------|
| action_id | UUID | 主键 |
| name | VARCHAR(255) | 动作名称，唯一 |
| execution_mode | VARCHAR(50) | Sync / Async / DryRun，决定是否等待结果 |
| endpoint | VARCHAR(255) | API 路由地址 |
| parameters_schema | JSON | 参数定义，用于 Function Call 元数据 |
| llm_context | TEXT | 给大模型的说明 |
| logic | TEXT | 执行逻辑描述，无预制实现时可据此生成 |
| status | VARCHAR(20) | 状态 |

动作通过边表 **triggers** 与术语/实体/指标关联。

---

## 四、边表（Edge Tables）— 业务关系路径

### 4.1 edge_has_join（表关联）

描述 **physical_entity ↔ physical_entity** 的 JOIN 关系。

| 字段 | 类型 | 说明 |
|------|------|------|
| source_entity_id | UUID | 源物理实体 |
| target_entity_id | UUID | 目标物理实体 |
| join_type | VARCHAR(50) | LEFT JOIN / INNER JOIN / FULL OUTER JOIN |
| join_condition | TEXT | 条件模板（如 `{source}.buyer_id = {target}.user_id`），Agent 套别名即可 |
| cardinality | VARCHAR(20) | 1:1 / 1:N / N:1 / N:M，用于提示聚合前需对 N 端去重，避免翻倍 |

约束：`(source_entity_id, target_entity_id)` 唯一。

---

### 4.2 edge_computes（指标由谁计算）

描述 **physical_entity → semantic_metric**：该表通过何种方式得到该指标。

| 字段 | 类型 | 说明 |
|------|------|------|
| source_entity_id | UUID | 物理实体 |
| target_metric_id | UUID | 指标 |
| compute_method | VARCHAR(50) | Aggregation / Direct_Extract / Window_Function |

约束：`(source_entity_id, target_metric_id)` 唯一。

---

### 4.3 edge_belongs_to（维度归属）

描述 **semantic_dimension → physical_entity**：维度来自哪张物理表。

| 字段 | 类型 | 说明 |
|------|------|------|
| source_dimension_id | UUID | 维度 |
| target_entity_id | UUID | 物理实体 |
| is_primary_source | BOOLEAN | 是否主来源，辅助锁定主表 |

约束：`(source_dimension_id, target_entity_id)` 唯一。

---

### 4.4 edge_has_attribute（术语拥有的维度）

描述 **semantic_term → semantic_dimension**：业务实体具备哪些逻辑属性。

| 字段 | 类型 | 说明 |
|------|------|------|
| source_term_id | UUID | 术语 |
| target_dimension_id | UUID | 维度 |
| weight | INT | 权重，用于多维分析时排序 |

约束：`(source_term_id, target_dimension_id)` 唯一。

---

### 4.5 edge_describes（证据描述对象）

描述 **knowledge_evidence → Entity/Metric/Dimension/Term**：证据挂载到哪类实体。

| 字段 | 类型 | 说明 |
|------|------|------|
| source_evidence_id | UUID | 证据 |
| target_type | VARCHAR(50) | Entity / Metric / Dimension / Term |
| target_id | UUID | 目标实体 ID |
| relevance_score | INT | 相关性 0–100 |
| applied_scenario | VARCHAR(100) | 应用场景（如 Exception_Handling、Definition） |

索引：`(target_type, target_id)`，便于按实体查证据。

---

### 4.6 edge_restricts（策略约束对象）

描述 **governance_policy → Entity/Dimension/Action**：策略作用在谁身上。

| 字段 | 类型 | 说明 |
|------|------|------|
| source_policy_id | UUID | 策略 |
| target_type | VARCHAR(50) | Entity / Dimension / Action |
| target_id | UUID | 目标 ID |
| enforcement_level | VARCHAR(50) | Strict / Warning / Audit_Only |
| applied_roles | TEXT[] | 生效角色（如 external_agent、intern） |

索引：`(target_type, target_id)`，便于按目标查策略。

---

### 4.7 edge_triggers（实体触发动作）

描述 **Term/Entity/Metric → agent_action**：访问某实体/指标时触发哪些动作。

| 字段 | 类型 | 说明 |
|------|------|------|
| source_type | VARCHAR(50) | Term / Entity / Metric |
| source_id | UUID | 源实体 ID |
| target_action_id | UUID | 动作 |
| trigger_condition | VARCHAR(100) | 触发条件（如 on_access、on_update、on_timeout） |
| is_blocking | BOOLEAN | 是否阻塞后续 SQL 执行 |

索引：`(source_type, source_id)`，便于按源查动作。

---

## 五、关系总览（概念）

```
semantic_term
    ├── has_attribute → semantic_dimension
    └── (经 dimension) belongs_to → physical_entity

semantic_dimension
    └── belongs_to → physical_entity

physical_entity
    ├── has_join ↔ physical_entity
    ├── computes → semantic_metric
    └── (被 dimension) belongs_to ← semantic_dimension

semantic_metric
    └── (被 entity) computes ← physical_entity

knowledge_evidence
    └── describes → Entity / Metric / Dimension / Term

governance_policy
    └── restricts → Entity / Dimension / Action

Term / Entity / Metric
    └── triggers → agent_action
```

---

## 六、设计要点小结

1. **llm_context**：所有点表与多数边表均含此字段，专门面向大模型做自然语言说明与约束，与机器用字段（如 physical_column、sql_snippet）分离。
2. **图模型**：点表 + 边表便于新增实体类型与关系类型，且适合做“从术语到表到指标”的路径推理。
3. **向量检索**：`knowledge_evidence.embedding` + HNSW 支持按问题语义召回金标准 SQL 与文档，再结合 `edge_describes` 做实体级挂载。
4. **治理与安全**：`governance_policy` + `edge_restricts` 支持按表/列/行与角色做脱敏与拦截，Agent 可根据 rule_definition 改写 SQL。
5. **可执行动作**：`agent_action` + `edge_triggers` 将“查什么”与“做什么”（调用哪个 API、是否阻塞）绑定，便于对话式执行与风控。

以上内容与 `create_semantic_layer.sql` 一一对应，可作为语义层的设计文档与 Onboarding 材料使用。

---

## 七、对 Agent 暴露的工具

Agent 通过两类工具与语义层交互：**Schema 查询工具**（只读元数据，不连库）和 **语义层 SQL 执行工具**（对 PostgreSQL 语义层执行 SELECT）。

### 7.1 Schema 查询工具（agent/semantic_layer_schema_tools.py）

在内存中基于 `create_semantic_layer.sql` 的 schema 定义返回表结构，无需连接数据库。由 `get_all_semantic_layer_schema_tools()` 统一注册到 Agent。

| 工具名 | 说明 | 参数 | 返回 |
|--------|------|------|------|
| `list_semantic_layer_tables` | 列出语义层所有表名（点表 + 边表） | 无 | JSON：`tables` 数组与 `count` |
| `get_semantic_layer_table_schema` | 按表名返回指定表的 schema | `table_name`：表名；`format`：`"text"` / `"json"` | 表结构（列名、类型、约束、注释） |
| `get_semantic_term_schema` | 返回 semantic_term 表 schema | `format`（可选） | 同上 |
| `get_physical_entity_schema` | 返回 physical_entity 表 schema | `format`（可选） | 同上 |
| `get_semantic_dimension_schema` | 返回 semantic_dimension 表 schema | `format`（可选） | 同上 |
| `get_semantic_metric_schema` | 返回 semantic_metric 表 schema | `format`（可选） | 同上 |
| `get_knowledge_evidence_schema` | 返回 knowledge_evidence 表 schema | `format`（可选） | 同上 |
| `get_governance_policy_schema` | 返回 governance_policy 表 schema | `format`（可选） | 同上 |
| `get_agent_action_schema` | 返回 agent_action 表 schema | `format`（可选） | 同上 |
| `get_edge_has_join_schema` | 返回 edge_has_join 表 schema | `format`（可选） | 同上 |
| `get_edge_computes_schema` | 返回 edge_computes 表 schema | `format`（可选） | 同上 |
| `get_edge_belongs_to_schema` | 返回 edge_belongs_to 表 schema | `format`（可选） | 同上 |
| `get_edge_has_attribute_schema` | 返回 edge_has_attribute 表 schema | `format`（可选） | 同上 |
| `get_edge_describes_schema` | 返回 edge_describes 表 schema | `format`（可选） | 同上 |
| `get_edge_restricts_schema` | 返回 edge_restricts 表 schema | `format`（可选） | 同上 |
| `get_edge_triggers_schema` | 返回 edge_triggers 表 schema | `format`（可选） | 同上 |

**`get_semantic_layer_table_schema` 的 table_name 可选值**：  
`semantic_term`, `physical_entity`, `semantic_dimension`, `semantic_metric`, `knowledge_evidence`, `governance_policy`, `agent_action`, `edge_has_join`, `edge_computes`, `edge_belongs_to`, `edge_has_attribute`, `edge_describes`, `edge_restricts`, `edge_triggers`。

### 7.2 语义层 SQL 执行工具（structured/tools.py）

| 工具名 | 说明 | 参数 | 返回 |
|--------|------|------|------|
| `get_data_from_semantic_layer` | 对 PostgreSQL 语义层执行**只读** SELECT | `sql`：SELECT 语句；`params`（可选）：命名参数 dict | JSON：`rows`、`column_names`、`row_count`；超过 50 行时仅返回前 50 行并附带说明 |

- **启用条件**：需在配置中提供 `postgresql_datasource_url`（见 `config/settings.py`），否则该工具不会注入到 Agent。
- **用途**：查询语义层表中的**实际数据**（术语、物理表、维度、指标、边表关系等），用于生成 SQL 前的元数据检索。业务数据查询应使用 `get_data_from_source`（如 MySQL）。

---

## 八、使用工具检索语义层的示例

以下为 Agent 在对话中检索语义层的典型流程与示例（先查 schema 再写 SQL，或直接写 SQL 查语义层数据）。

### 8.1 列出所有语义层表

**调用**：`list_semantic_layer_tables()`

**返回示例**：
```json
{
  "tables": [
    "semantic_term", "physical_entity", "semantic_dimension", "semantic_metric",
    "knowledge_evidence", "governance_policy", "agent_action",
    "edge_has_join", "edge_computes", "edge_belongs_to", "edge_has_attribute",
    "edge_describes", "edge_restricts", "edge_triggers"
  ],
  "count": 14
}
```

### 8.2 查看某张表的结构再写 SQL

**步骤 1**：`get_semantic_layer_table_schema(table_name="semantic_metric", format="text")`  
得到列名与类型后，再调用 `get_data_from_semantic_layer` 查数据。

**步骤 2**：`get_data_from_semantic_layer(sql="SELECT name, sql_snippet, unit, supported_grains FROM semantic_metric WHERE status = 'Active' LIMIT 20")`

**返回示例**：
```json
{
  "rows": [
    ["GMV", "SUM(amount)", "元", ["day", "city", "user"]],
    ["订单量", "COUNT(DISTINCT order_id)", "单", ["day", "city"]]
  ],
  "column_names": ["name", "sql_snippet", "unit", "supported_grains"],
  "row_count": 2
}
```

### 8.3 查“某指标来自哪张表”

先查 `edge_computes` 与 `physical_entity` 的 schema，再执行：

```sql
SELECT m.name AS metric_name, pe.schema_name, pe.table_name, ec.compute_method
FROM semantic_metric m
JOIN edge_computes ec ON ec.target_metric_id = m.metric_id
JOIN physical_entity pe ON pe.entity_id = ec.source_entity_id
WHERE m.name = 'GMV' AND m.status = 'Active';
```

通过 `get_data_from_semantic_layer(sql=上述 SQL)` 得到指标对应的物理表及计算方式。

### 8.4 查“某张表有哪些维度、列名”

```sql
SELECT d.name AS dimension_name, d.physical_column, d.data_type, ebt.is_primary_source
FROM physical_entity pe
JOIN edge_belongs_to ebt ON ebt.target_entity_id = pe.entity_id
JOIN semantic_dimension d ON d.dimension_id = ebt.source_dimension_id
WHERE pe.table_name = 'orders' AND pe.status = 'Active' AND d.status = 'Active';
```

用于生成 SELECT / WHERE / GROUP BY 时确定可用列。

### 8.5 查“两表如何 JOIN”

```sql
SELECT pe_s.table_name AS source_table, pe_t.table_name AS target_table,
       ej.join_type, ej.join_condition, ej.cardinality
FROM edge_has_join ej
JOIN physical_entity pe_s ON pe_s.entity_id = ej.source_entity_id
JOIN physical_entity pe_t ON pe_t.entity_id = ej.target_entity_id
WHERE pe_s.status = 'Active' AND pe_t.status = 'Active';
```

Agent 可根据 `join_condition` 模板（如 `{source}.buyer_id = {target}.user_id`）生成 JOIN 子句。

### 8.6 查“某术语对应哪些维度（属性）”

```sql
SELECT st.name AS term_name, sd.name AS dimension_name, sd.physical_column, eha.weight
FROM semantic_term st
JOIN edge_has_attribute eha ON eha.source_term_id = st.term_id
JOIN semantic_dimension sd ON sd.dimension_id = eha.target_dimension_id
WHERE st.name = '订单' AND st.status = 'Active'
ORDER BY eha.weight DESC;
```

用于从业务术语反查可用的分析维度与物理列。

### 8.7 查“某实体/指标上挂了哪些治理策略”

```sql
SELECT gp.name, gp.policy_level, gp.enforcement_type, er.enforcement_level, er.applied_roles
FROM governance_policy gp
JOIN edge_restricts er ON er.source_policy_id = gp.policy_id
WHERE er.target_type = 'Entity' AND er.target_id = '某个 entity_id 的 UUID'
  AND gp.status = 'Active';
```

用于在生成 SQL 前确认是否需要脱敏、过滤或拦截。

### 8.8 推荐检索顺序小结

1. **不知道有哪些表** → `list_semantic_layer_tables()`
2. **不知道某表有哪些列** → `get_semantic_layer_table_schema(table_name="...", format="text")`
3. **要查语义层里的实际数据**（指标列表、表列表、JOIN 关系等）→ `get_data_from_semantic_layer(sql="SELECT ...")`，SQL 中的表名、列名需与 schema 一致（可先通过步骤 1、2 确认）。
