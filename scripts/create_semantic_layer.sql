-- ============================================================================
-- [清空] 若表已存在则先删除，便于重复执行本脚本重建语义层
-- 按依赖顺序：先删边表，再删点表
-- ============================================================================
DROP TABLE IF EXISTS edge_triggers CASCADE;
DROP TABLE IF EXISTS edge_restricts CASCADE;
DROP TABLE IF EXISTS edge_describes CASCADE;
DROP TABLE IF EXISTS edge_has_attribute CASCADE;
DROP TABLE IF EXISTS edge_belongs_to CASCADE;
DROP TABLE IF EXISTS edge_computes CASCADE;
DROP TABLE IF EXISTS edge_has_join CASCADE;
DROP TABLE IF EXISTS knowledge_evidence CASCADE;
DROP TABLE IF EXISTS governance_policy CASCADE;
DROP TABLE IF EXISTS agent_action CASCADE;
DROP TABLE IF EXISTS semantic_metric CASCADE;
DROP TABLE IF EXISTS semantic_dimension CASCADE;
DROP TABLE IF EXISTS physical_entity CASCADE;
DROP TABLE IF EXISTS semantic_term CASCADE;

-- ============================================================================
-- [环境准备] 启用必备的数据库扩展
-- ============================================================================
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================================
-- 第一部分：【点表】核心业务实体 (Node Tables)
-- ============================================================================

-- 1. 业务术语与逻辑实体表 (Semantic Terms)
-- 统一企业黑话与高度抽象的业务实体
CREATE TABLE semantic_term (
    term_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL UNIQUE,
    domain VARCHAR(100), -- 所属业务域（如 Finance 财务, Growth 增长）。帮助 Agent 在多义词冲突时限定上下文范围。     
    synonyms TEXT[],  -- 同义词库。（如 ["GMV", "流水", "交易总额"]），扩展 Agent 的识别能力                     
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. 物理实体表 (Physical Entities: Tables & Views)
-- 描述业务数据所在底层数据仓库的物理存储位置
CREATE TABLE physical_entity (
    entity_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    entity_type VARCHAR(50) CHECK (entity_type IN ('PhysicalTable', 'VirtualView')), -- 物理类型（PhysicalTable 物理表, VirtualView 逻辑视图）
    database_name VARCHAR(100),            -- 物理库名（如 postgres, hive）
    schema_name VARCHAR(100),              -- 物理模式名（如 public, dwd）
    table_name VARCHAR(100) NOT NULL,      -- 真实的物理表名
    layer VARCHAR(50) CHECK (layer IN ('ODS', 'DWD', 'DWS', 'ADS')), -- 数仓分层（如 ODS, DWD, DWS），指导 Agent 优先选择加工好的高质量数据。
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(database_name, schema_name, table_name)
);

-- 3. 业务维度表 (Semantic Dimensions)
-- 描述业务实体（semantic_term）的具体属性，承接物理列与业务概念的映射。通常通过belongs_to边表关联到physical_entity
CREATE TABLE semantic_dimension (
    dimension_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,            
    physical_column VARCHAR(100) NOT NULL, -- 映射到底层物理表的列名。Agent 生成 SELECT 或 WHERE 子句时实际使用的英文字段名。
    data_type VARCHAR(50) NOT NULL,        -- 数据类型（如VARCHAR，INI，TIMESTAMP）。让 Agent 知道在使用该列时是否需要加单引号（如字符串）或使用特定的日期函数。
    is_primary_key BOOLEAN DEFAULT FALSE,  -- 是否主键。让 Agent 知道该列是否可以作为 GROUP BY 或 DISTINCT 的依据
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 4. 业务指标表 (Semantic Metrics)
-- 承载业务关心的指标计算逻辑
CREATE TABLE semantic_metric (
    metric_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL UNIQUE,     
    calculation_formula TEXT,              -- 给人类看的公式/伪代码计算逻辑（如 订单总额 - 退款总额）
    sql_snippet TEXT NOT NULL,             -- 给 Agent 实际执行的 SQL 片段（如 SELECT SUM(amount) - SUM(refund_amount) FROM orders）
    unit VARCHAR(50),                      -- 度量单位（如元，人，次，用于 Agent 最终格式化输出回复。
    supported_grains TEXT[],               -- 支持的下钻粒度（如 ["day", "city", "user"]）。防止大模型强行按不支持的维度进行 GROUP BY 导致查询报错。
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE knowledge_evidence (
    evidence_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,            -- 证据标题（如：Q3财报营收对齐会议纪要）
    evidence_type VARCHAR(50) CHECK (
        evidence_type IS NULL
        OR evidence_type IN ('Golden_SQL', 'Meeting_Note', 'Wiki_Rule')
    ),                                     -- 证据类型：语义上的证据类别；无法明确时可置 NULL
    raw_text TEXT NOT NULL,                -- 原始文本语料
    confidence_score INT CHECK (confidence_score BETWEEN 0 AND 100), -- 置信度（0-100），用于召回排序
    llm_context TEXT NOT NULL,             -- 提炼后直接喂给大模型的精华片段
    embedding vector(1024),                -- 文本向量，使用 BAAI/bge-m3 (1024 维) 进行相似度检索
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (name)
);

-- 针对证据表建立向量索引 + 常用过滤索引，支持毫秒级相似度召回与快速过滤
CREATE INDEX IF NOT EXISTS idx_evidence_vector_hnsw ON knowledge_evidence USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_evidence_type_status ON knowledge_evidence (evidence_type, status);

-- 6. 治理策略表 (Governance Policies)
-- 定义数据脱敏、过滤、屏蔽等治理策略，用于保护敏感数据
CREATE TABLE governance_policy (
    policy_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,            
    policy_level VARCHAR(50) CHECK (policy_level IN ('Row', 'Column', 'Table')), -- 策略生效层级（如 Row 行级, Column 列级, Table 表级）
    enforcement_type VARCHAR(50) CHECK (enforcement_type IN ('Masking', 'Filtering', 'Block')), -- 执行类型（如 Masking 脱敏, Filtering 过滤, Block 屏蔽）
    rule_definition TEXT NOT NULL,         -- 具体的执行规则，大模型会根据这个定义（例如：将所有手机号替换为星号）去改写最终生成的sql
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 7. 动作与工具表 (Agent Actions)
-- 定义具体的系统动作与工具，如查询、分析、报告生成等
CREATE TABLE agent_action (
    action_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL UNIQUE,     
    execution_mode VARCHAR(50) CHECK (execution_mode IN ('Sync', 'Async', 'DryRun')), -- 执行模式（如 Sync 同步, Async 异步, DryRun 仅预检）告诉Agent调用后是应该原地等待结果，还是异步返回id
    endpoint VARCHAR(255) NOT NULL,         -- API路由，真实执行该动作的后端服务地址（如 http://api.example.com/query）
    parameters_schema JSON NOT NULL,        -- 参数定义规范，作为Function Call的元数据
    llm_context TEXT NOT NULL, 
    status VARCHAR(20) DEFAULT 'Active',
    logic TEXT,                   -- action的执行逻辑，如果不存在预制action，则需要根据这个logic生成action
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);


-- ============================================================================
-- 第二部分：【边表】业务关系路径 (Edge Tables)
-- ============================================================================

-- 1. 表关联路径 (HAS_JOIN)
-- 描述物理实体表之间的关联关系，支持多对多、一对多、一对一等关联类型，即Entity-HAS_JOIN-Entity
CREATE TABLE edge_has_join (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_entity_id UUID NOT NULL REFERENCES physical_entity(entity_id) ON DELETE CASCADE,
    target_entity_id UUID NOT NULL REFERENCES physical_entity(entity_id) ON DELETE CASCADE,
    
    join_type VARCHAR(50) CHECK (join_type IN ('LEFT JOIN', 'INNER JOIN', 'FULL OUTER JOIN')), -- 推荐的连接类型
    join_condition TEXT NOT NULL,          -- 连接条件模板（如 {source}.buyer_id = {target}.user_id）。Agent 生成 SQL 时无需猜测关联字段，直接将别名套入模板即可
    cardinality VARCHAR(20) CHECK (cardinality IN ('1:1', '1:N', 'N:1', 'N:M')), -- 基数/数据行数关系。如果标识为 1:N 或 N:M，系统级 Prompt 需要警告 Agent：“在聚合计算前，必须先在子查询中对 target 表进行去重（GROUP BY），否则会导致 source 表的金额翻倍”。
    
    llm_context TEXT,                      
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_entity_id, target_entity_id)
);

-- 2. 指标血缘加工 (COMPUTES)
-- 描述物理实体表如何通过计算生成指标，支持聚合、直接提取、窗口函数等计算方式，即Entity-COMPUTES-Metric
CREATE TABLE edge_computes (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_entity_id UUID NOT NULL REFERENCES physical_entity(entity_id) ON DELETE CASCADE,
    target_metric_id UUID NOT NULL REFERENCES semantic_metric(metric_id) ON DELETE CASCADE,
    
    compute_method VARCHAR(50) CHECK (compute_method IN ('Aggregation', 'Direct_Extract', 'Window_Function')), -- 计算方式。告诉 Agent 该指标是通过普通聚合（SUM/COUNT）、直接抽取还是复杂的窗口函数得出的
    
    llm_context TEXT,                      
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_entity_id, target_metric_id)
);

-- 3. 维度归属映射 (BELONGS_TO)
-- 描述业务维度表如何归属到物理实体表，即逻辑属性对应到哪些物理表，即Dimension-BELONGS_TO-Entity
CREATE TABLE edge_belongs_to (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_dimension_id UUID NOT NULL REFERENCES semantic_dimension(dimension_id) ON DELETE CASCADE,
    target_entity_id UUID NOT NULL REFERENCES physical_entity(entity_id) ON DELETE CASCADE,
    
    is_primary_source BOOLEAN DEFAULT TRUE,  -- 是否主来源。主来源的维度可以作为该实体的唯一标识，辅助Agent在多维分析时快速锁定目标。
    
    llm_context TEXT,
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_dimension_id, target_entity_id)
);

-- 4. 术语属性拆解 (HAS_ATTRIBUTE)
-- 描述业务实体具有哪些业务维度（逻辑属性），sematic_term通常通过has_attribute边表关联到semantic_dimension，即Term-HAS_ATTRIBUTE-Dimension
CREATE TABLE edge_has_attribute (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_term_id UUID NOT NULL REFERENCES semantic_term(term_id) ON DELETE CASCADE,
    target_dimension_id UUID NOT NULL REFERENCES semantic_dimension(dimension_id) ON DELETE CASCADE,
    
    weight INT DEFAULT 1,   -- 权重。用于衡量维度对实体的重要性，辅助Agent在多维分析时快速锁定目标。
    
    llm_context TEXT,                      
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_term_id, target_dimension_id)
);

-- 5. 知识证据挂载 (DESCRIBES)
-- 描述知识证据如何挂载到业务实体、物理表实体、指标、维度等。即Evidence-DESCRIBES-Entity/Metric/Dimension/Term
CREATE TABLE edge_describes (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_evidence_id UUID NOT NULL REFERENCES knowledge_evidence(evidence_id) ON DELETE CASCADE,
    
    target_type VARCHAR(50) CHECK (target_type IN ('Entity', 'Metric', 'Dimension', 'Term')),
    target_id UUID NOT NULL, 
    
    relevance_score INT CHECK (relevance_score BETWEEN 0 AND 100), -- 相关性得分。用于衡量证据与目标的相关性，辅助Agent在多维分析时快速锁定目标。
    applied_scenario VARCHAR(100), -- 应用场景（如 Exception_Handling 异常处理, Definition 口径定义）。当用户询问“异常数据”时，优先召回此类文档。
    
    llm_context TEXT,
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_evidence_id, target_type, target_id)
);
CREATE INDEX idx_edge_desc_target ON edge_describes(target_type, target_id);

-- 6. 安全治理拦截 (RESTRICTS)
-- 描述治理策略如何应用到业务实体/物理实体表/Action。即Policy-RESTRICTS-Entity/PhysicalEntity/Action
CREATE TABLE edge_restricts (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_policy_id UUID NOT NULL REFERENCES governance_policy(policy_id) ON DELETE CASCADE,
    
    target_type VARCHAR(50) CHECK (target_type IN ('Entity', 'Dimension', 'Action')),
    target_id UUID NOT NULL,
    
    enforcement_level VARCHAR(50) CHECK (enforcement_level IN ('Strict', 'Warning', 'Audit_Only')), -- 执行级别（如 Strict 严格, Warning 警告, Audit_Only 仅审计）Strict 表示大模型生成的 SQL 必须无条件加上脱敏函数；Warning 表示仅在返回结果时向用户提示数据敏感。
    applied_roles TEXT[],    -- 生效角色群组。例如 ['external_agent', 'intern']，用于判断当前提问的用户是否命中该拦截规则。              
    
    llm_context TEXT,                      
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_policy_id, target_type, target_id)
);
CREATE INDEX idx_edge_restricts_target ON edge_restricts(target_type, target_id);

-- 7. 系统动作触发 (TRIGGERS)
-- 定义特定实体，指标相关的action，即Entity/Metric-TRIGGERS-Action
CREATE TABLE edge_triggers (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_type VARCHAR(50) CHECK (source_type IN ('Term', 'Entity', 'Metric')),
    source_id UUID NOT NULL,
    
    target_action_id UUID NOT NULL REFERENCES agent_action(action_id) ON DELETE CASCADE,
    
    trigger_condition VARCHAR(100) NOT NULL, -- 触发事件（如on_access被查询时触发，on_update被修改时触发， on_timeout超时出发）
    is_blocking BOOLEAN DEFAULT FALSE,       -- 是否阻塞。True 表示触发后直接阻塞后续的SQL执行；False 表示触发后继续执行后续的SQL
    
    llm_context TEXT,                        
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_type, source_id, target_action_id)
);
CREATE INDEX idx_edge_triggers_source ON edge_triggers(source_type, source_id);