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

-- 1. 业务术语表 (Semantic Terms)
CREATE TABLE semantic_term (
    term_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL UNIQUE,     
    domain VARCHAR(100),                   
    synonyms TEXT[],                       
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. 物理实体表 (Physical Entities: Tables & Views)
CREATE TABLE physical_entity (
    entity_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    entity_type VARCHAR(50) CHECK (entity_type IN ('PhysicalTable', 'VirtualView')),
    database_name VARCHAR(100),            
    schema_name VARCHAR(100),              
    table_name VARCHAR(100) NOT NULL,      
    layer VARCHAR(50) CHECK (layer IN ('ODS', 'DWD', 'DWS', 'ADS')), 
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(database_name, schema_name, table_name)
);

-- 3. 业务维度表 (Semantic Dimensions)
CREATE TABLE semantic_dimension (
    dimension_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,            
    physical_column VARCHAR(100) NOT NULL, 
    data_type VARCHAR(50) NOT NULL,        
    is_primary_key BOOLEAN DEFAULT FALSE,  
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 4. 业务指标表 (Semantic Metrics)
CREATE TABLE semantic_metric (
    metric_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL UNIQUE,     
    calculation_formula TEXT,              
    sql_snippet TEXT NOT NULL,             
    unit VARCHAR(50),                      
    supported_grains TEXT[],               
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 5. 业务证据与向量切片融合表 (Knowledge Evidence)
-- 5. 业务证据与向量切片融合表 (Knowledge Evidence)
CREATE TABLE knowledge_evidence (
    evidence_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,            -- 证据标题（如：Q3财报营收对齐会议纪要）
    evidence_type VARCHAR(50) CHECK (evidence_type IN ('Golden_SQL', 'Meeting_Note', 'Wiki_Rule')),
    
    -- [核心修改点] 直接存储未经任何加工的原始文本语料
    raw_text TEXT NOT NULL,                
    
    confidence_score INT CHECK (confidence_score BETWEEN 0 AND 100), 
    
    -- 提炼字段：经过 Chunking 或清洗后，直接喂给大模型的精华片段
    llm_context TEXT NOT NULL,             
    
    -- 切片字段：如果 raw_text 极长，它会被切分为多条记录，用此字段记录原文档的顺序
    chunk_index INT DEFAULT 0,             
    
    -- 向量字段：针对 llm_context 内容生成的稠密向量
    embedding vector(1536),                
    
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 针对证据表直接建立向量索引，支持毫秒级相似度召回
CREATE INDEX idx_evidence_vector_hnsw ON knowledge_evidence USING hnsw (embedding vector_cosine_ops);

-- 6. 治理策略表 (Governance Policies)
CREATE TABLE governance_policy (
    policy_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,            
    policy_level VARCHAR(50) CHECK (policy_level IN ('Row', 'Column', 'Table')),
    enforcement_type VARCHAR(50) CHECK (enforcement_type IN ('Masking', 'Filtering', 'Block')),
    rule_definition TEXT NOT NULL,         
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 7. 动作与工具表 (Agent Actions)
CREATE TABLE agent_action (
    action_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL UNIQUE,     
    execution_mode VARCHAR(50) CHECK (execution_mode IN ('Sync', 'Async', 'DryRun')),
    endpoint VARCHAR(255) NOT NULL,        
    parameters_schema JSON NOT NULL,       
    llm_context TEXT NOT NULL,             
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);


-- ============================================================================
-- 第二部分：【边表】业务关系路径 (Edge Tables)
-- ============================================================================

-- 1. 表关联路径 (HAS_JOIN)
CREATE TABLE edge_has_join (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_entity_id UUID NOT NULL REFERENCES physical_entity(entity_id) ON DELETE CASCADE,
    target_entity_id UUID NOT NULL REFERENCES physical_entity(entity_id) ON DELETE CASCADE,
    
    join_type VARCHAR(50) CHECK (join_type IN ('LEFT JOIN', 'INNER JOIN', 'FULL OUTER JOIN')),
    join_condition TEXT NOT NULL,          
    cardinality VARCHAR(20) CHECK (cardinality IN ('1:1', '1:N', 'N:1', 'N:M')), 
    
    llm_context TEXT,                      
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_entity_id, target_entity_id)
);

-- 2. 指标血缘加工 (COMPUTES)
CREATE TABLE edge_computes (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_entity_id UUID NOT NULL REFERENCES physical_entity(entity_id) ON DELETE CASCADE,
    target_metric_id UUID NOT NULL REFERENCES semantic_metric(metric_id) ON DELETE CASCADE,
    
    compute_method VARCHAR(50) CHECK (compute_method IN ('Aggregation', 'Direct_Extract', 'Window_Function')),
    update_frequency VARCHAR(50),          
    
    llm_context TEXT,                      
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_entity_id, target_metric_id)
);

-- 3. 维度归属映射 (BELONGS_TO)
CREATE TABLE edge_belongs_to (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_dimension_id UUID NOT NULL REFERENCES semantic_dimension(dimension_id) ON DELETE CASCADE,
    target_entity_id UUID NOT NULL REFERENCES physical_entity(entity_id) ON DELETE CASCADE,
    
    is_primary_source BOOLEAN DEFAULT TRUE, 
    
    llm_context TEXT,
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_dimension_id, target_entity_id)
);

-- 4. 术语属性拆解 (HAS_ATTRIBUTE)
CREATE TABLE edge_has_attribute (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_term_id UUID NOT NULL REFERENCES semantic_term(term_id) ON DELETE CASCADE,
    target_dimension_id UUID NOT NULL REFERENCES semantic_dimension(dimension_id) ON DELETE CASCADE,
    
    weight INT DEFAULT 1,                  
    
    llm_context TEXT,                      
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_term_id, target_dimension_id)
);

-- 5. 知识证据挂载 (DESCRIBES)
CREATE TABLE edge_describes (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_evidence_id UUID NOT NULL REFERENCES knowledge_evidence(evidence_id) ON DELETE CASCADE,
    
    target_type VARCHAR(50) CHECK (target_type IN ('Entity', 'Metric', 'Dimension', 'Term')),
    target_id UUID NOT NULL, 
    
    relevance_score INT CHECK (relevance_score BETWEEN 0 AND 100), 
    applied_scenario VARCHAR(100),         
    
    llm_context TEXT,
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_evidence_id, target_type, target_id)
);
CREATE INDEX idx_edge_desc_target ON edge_describes(target_type, target_id);

-- 6. 安全治理拦截 (RESTRICTS)
CREATE TABLE edge_restricts (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_policy_id UUID NOT NULL REFERENCES governance_policy(policy_id) ON DELETE CASCADE,
    
    target_type VARCHAR(50) CHECK (target_type IN ('Entity', 'Dimension', 'Action')),
    target_id UUID NOT NULL,
    
    enforcement_level VARCHAR(50) CHECK (enforcement_level IN ('Strict', 'Warning', 'Audit_Only')),
    applied_roles TEXT[],                  
    
    llm_context TEXT,                      
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_policy_id, target_type, target_id)
);
CREATE INDEX idx_edge_restricts_target ON edge_restricts(target_type, target_id);

-- 7. 系统动作触发 (TRIGGERS)
CREATE TABLE edge_triggers (
    edge_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_type VARCHAR(50) CHECK (source_type IN ('Entity', 'Metric')),
    source_id UUID NOT NULL,
    
    target_action_id UUID NOT NULL REFERENCES agent_action(action_id) ON DELETE CASCADE,
    
    trigger_condition VARCHAR(100) NOT NULL, 
    is_blocking BOOLEAN DEFAULT FALSE,       
    
    llm_context TEXT,                        
    status VARCHAR(20) DEFAULT 'Active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_type, source_id, target_action_id)
);
CREATE INDEX idx_edge_triggers_source ON edge_triggers(source_type, source_id);