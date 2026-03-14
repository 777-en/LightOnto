-- ============================================================================
-- 从 gonghang_ontology.yaml 向语义层表插入元数据
-- 依赖: 先执行 create_semantic_layer.sql 创建表结构
-- ============================================================================

-- ============================================================================
-- [清空] 清空本脚本将写入的语义层表，便于重复执行时数据一致
-- 按依赖顺序：先清边表，再清点表
-- ============================================================================
TRUNCATE TABLE edge_has_join, edge_computes, edge_belongs_to, edge_has_attribute,
  physical_entity, semantic_term, semantic_dimension, semantic_metric
RESTART IDENTITY CASCADE;

-- ============================================================================
-- 第一部分：物理实体 (physical_entity) — 本体中的表
-- 对应 create_semantic_layer 中的 physical_entity：物理库/模式/表名、数仓分层、llm_context
-- ============================================================================
INSERT INTO physical_entity (entity_type, schema_name, table_name, layer, llm_context)
VALUES
  ('PhysicalTable', 'public', 'dam_par_organ', 'DWD',
   '机构主数据表。字段: organ_code(机构ID/PK), organ_name(机构名称), organ_level(机构层级), parent_code(父亲节点), data_date(更新时间)。用于组织架构与机构下钻。'),
  ('PhysicalTable', 'public', 'all_report_desc', 'DWD',
   '指标描述主表。字段: REPORT_ID(报表ID), REPORT_NAME(报表名), REPORT_TAB(页签名), REPORT_NO(页签序号), kpi_name(别名展现/PK), kpi_flag(标志1查指标2公式), kpi_code(指标ID), kpi_attribute(指标属性), prod_code(产品ID), curr_cd(币种), unit(进制单位), index_no(展现顺序), custom_formula, kpi_content, look_flag, default_show_unit, show_sub_level, show_on_homepage, analysis_flag, index_property_unit, sector, analyze_flag_all。'),
  ('PhysicalTable', 'public', 'index_name_rank_person', 'DWS',
   '客户排名/下钻表。字段: id(PK), KPI_NAME_ID(KPI的ID号), KPI_NAME(KPI名称别名), PARTY_ID(客户号), balance, MINUS_DATA(同比变化), START_DATE/END_DATE, PARTY_NAME(客户姓名), CUST_DESC(客户特征), ORGAN_CODE(MOVA地区号), CURR_TYPE(币种), RANKNUM(机构排名), UPD_LAST_DATE(更新时间)。'),
  ('PhysicalTable', 'public', 'index_name_rank_organ', 'DWS',
   '产品排名/下钻表。字段: KPI_NAME_ID, KPI_NAME, ORGAN_CODE(MOVA机构ID), PROD_CODE(内部产品ID), CURR_TYPE, balance, MINUS_DATA, START_DATE, END_DATE, MPVSPROD_CODE(外部产品ID), MPVSPROD_NAME(外部产品名称), RANKNUM(排名), UPD_LAST_DATE。'),
  ('PhysicalTable', 'public', 'das_kpi_fn_all_3', 'DWS',
   'KPI宽表。字段: all_key(指标主键 ORGAN_CODE#ORGAN_TYPE#CURR_CD#DATA_DATE), ORGAN_CODE, ORGAN_TYPE(1=bom机构 2=mova机构), CURR_CD(币种), DATA_DATE(指标日期), NOW_UPD_DATE, INDEX1~INDEXn 指标值。本外币存款/贷款、理财、营业收入等均出自此表。')
ON CONFLICT (database_name, schema_name, table_name) DO NOTHING;
-- 建表 UNIQUE(database_name, schema_name, table_name)：未填 database_name 时为 NULL，多行 schema_name/table_name 不同则不冲突。

-- ============================================================================
-- 第二部分：业务术语 (semantic_term) — 本体实体名与核心指标名
-- 对应 create_semantic_layer 中的 semantic_term：name、domain、llm_context
-- ============================================================================
INSERT INTO semantic_term (name, domain, llm_context)
VALUES
  ('机构', '工行领域', '组织架构中的机构(Organ)。对应表 dam_par_organ，主键 organ_code，可下钻客户、产品及各类KPI。'),
  ('指标描述', '工行领域', '指标元数据(KpiDescription)。对应表 all_report_desc，含 kpi_code、kpi_attribute、prod_code、kpi_name 等。'),
  ('客户', '工行领域', '客户排名/下钻(Person)。对应表 index_name_rank_person，按机构与指标名称排名，含 party_name、party_id、balance、同比等。'),
  ('产品', '工行领域', '产品排名/下钻(Product)。对应表 index_name_rank_organ，按机构与指标名称排名，含产品名、余额、同比等。'),
  ('本外币公司存款日均余额', '工行领域', 'KPI: 公司存款日均余额(本外币合计)。来源 das_kpi_fn_all_3，curr_cd=994，值列 INDEX7。'),
  ('人民币公司存款日均余额', '工行领域', 'KPI: 公司存款日均余额(人民币)。来源 das_kpi_fn_all_3，curr_cd=001，值列 INDEX7。'),
  ('外币公司存款日均余额', '工行领域', 'KPI: 公司存款日均余额(外币)。来源 das_kpi_fn_all_3，curr_cd=992，值列 INDEX7。'),
  ('公司定期存款日均余额', '工行领域', 'KPI: 公司定期存款日均余额。来源 das_kpi_fn_all_3，值列 INDEX141。'),
  ('公司活期存款日均余额', '工行领域', 'KPI: 公司活期存款日均余额。来源 das_kpi_fn_all_3，值列 INDEX140。'),
  ('法人理财', '工行领域', 'KPI: 法人理财。来源 das_kpi_fn_all_3，值列 INDEX22。'),
  ('本外币个人贷款日均余额', '工行领域', 'KPI: 个人贷款日均余额(本外币)。来源 das_kpi_fn_all_3，值列 INDEX4。'),
  ('个人住房贷款日均余额', '工行领域', 'KPI: 个人住房贷款日均余额。来源 das_kpi_fn_all_3，值列 INDEX148。'),
  ('个人消费贷款日均余额', '工行领域', 'KPI: 个人消费贷款日均余额。来源 das_kpi_fn_all_3，值列 INDEX149。'),
  ('个人经营性贷款日均余额', '工行领域', 'KPI: 个人经营性贷款日均余额。来源 das_kpi_fn_all_3，值列 INDEX150。'),
  ('营业收入', '工行领域', 'KPI: 营业收入。来源 das_kpi_fn_all_3，值列 INDEX17。'),
  ('手佣净收入', '工行领域', 'KPI: 手佣净收入。来源 das_kpi_fn_all_3，值列 INDEX12。'),
  ('利息净收入', '工行领域', 'KPI: 利息净收入。来源 das_kpi_fn_all_3，值列 INDEX11。'),
  ('各项贷款', '工行领域', 'KPI: 各项贷款。来源 das_kpi_fn_all_3，值列 INDEX133。'),
  ('各项存款', '工行领域', 'KPI: 各项存款。来源 das_kpi_fn_all_3，值列 INDEX132。')
ON CONFLICT (name) DO NOTHING;

-- ============================================================================
-- 第三部分：业务维度 (semantic_dimension) — 与 build_database_sql 原始 schema 对齐
-- 对应 create_semantic_layer 中的 semantic_dimension：physical_column 映射物理列，data_type/is_primary_key 供 Agent 生成 SQL
-- ============================================================================
INSERT INTO semantic_dimension (name, physical_column, data_type, is_primary_key, llm_context)
VALUES
  -- dam_par_organ
  ('organ_code', 'organ_code', 'string', true, '机构编码，机构主键。'),
  ('organ_level', 'organ_level', 'string', false, '机构层级。'),
  ('organ_name', 'organ_name', 'string', false, '机构名称。'),
  ('parent_code', 'parent_code', 'string', false, '上级机构编码。'),
  ('data_date', 'data_date', 'string', false, '机构表更新时间。'),
  -- all_report_desc
  ('kpi_code', 'kpi_code', 'string', false, '指标编码。'),
  ('kpi_attribute', 'kpi_attribute', 'string', false, '指标属性。'),
  ('prod_code', 'prod_code', 'string', false, '产品编码。'),
  ('kpi_name', 'kpi_name', 'string', true, '指标名称/别名，指标描述主键。'),
  ('curr_cd', 'curr_cd', 'string', false, '指标描述表币种。'),
  ('index_no', 'index_no', 'string', false, '展现顺序。'),
  ('REPORT_ID', 'REPORT_ID', 'string', false, '报表ID。'),
  ('REPORT_NAME', 'REPORT_NAME', 'string', false, '报表名称。'),
  ('REPORT_TAB', 'REPORT_TAB', 'string', false, '页签名字。'),
  ('REPORT_NO', 'REPORT_NO', 'string', false, '页签序号。'),
  ('kpi_flag', 'kpi_flag', 'string', false, '标志：1-按kpi_code等查指标，2-取公式。'),
  ('unit', 'unit', 'string', false, '进制单位。'),
  ('index_num', 'index_num', 'string', false, '序号(兼容别名)。'),
  -- index_name_rank_person
  ('id', 'id', 'string', true, '客户排名表主键。'),
  ('KPI_NAME_ID', 'KPI_NAME_ID', 'string', false, 'KPI的ID号。'),
  ('KPI_NAME', 'KPI_NAME', 'string', false, 'KPI名称别名。'),
  ('PARTY_ID', 'PARTY_ID', 'string', false, '客户号。'),
  ('balance', 'balance', 'string', false, '当前值/余额。'),
  ('MINUS_DATA', 'MINUS_DATA', 'string', false, '同比变化值。'),
  ('START_DATE', 'START_DATE', 'string', false, '开始日期。'),
  ('END_DATE', 'END_DATE', 'string', false, '结束日期。'),
  ('PARTY_NAME', 'PARTY_NAME', 'string', false, '客户姓名。'),
  ('CUST_DESC', 'CUST_DESC', 'string', false, '客户特征描述。'),
  ('CURR_TYPE', 'CURR_TYPE', 'string', false, '币种类型。'),
  ('RANKNUM', 'RANKNUM', 'string', false, '排名序号。'),
  ('UPD_LAST_DATE', 'UPD_LAST_DATE', 'string', false, '更新时间。'),
  -- 兼容小写列名(部分库为小写)
  ('ranknum', 'ranknum', 'string', false, '排名序号(小写)。'),
  ('party_name', 'party_name', 'string', false, '客户名称(小写)。'),
  ('party_id', 'party_id', 'string', false, '客户号(小写)。'),
  ('minus_data', 'minus_data', 'string', false, '同比变化(小写)。'),
  ('start_date', 'start_date', 'string', false, '开始日期(小写)。'),
  ('end_date', 'end_date', 'string', false, '结束日期(小写)。'),
  ('cust_desc', 'cust_desc', 'string', false, '客户特征(小写)。'),
  ('curr_type', 'curr_type', 'string', false, '币种类型(小写)。'),
  -- index_name_rank_organ
  ('PROD_CODE', 'PROD_CODE', 'string', false, '内部产品ID。'),
  ('MPVSPROD_CODE', 'MPVSPROD_CODE', 'string', false, '外部产品ID。'),
  ('MPVSPROD_NAME', 'MPVSPROD_NAME', 'string', false, '外部产品名称。'),
  ('mpvsprod_name', 'mpvsprod_name', 'string', false, '产品名称(小写)。'),
  -- das_kpi_fn_all_3
  ('ORGAN_CODE', 'ORGAN_CODE', 'string', true, 'KPI表机构编码；排名表为MOVA地区号。'),
  ('all_key', 'all_key', 'string', true, 'KPI表指标主键 ORGAN_CODE#ORGAN_TYPE#CURR_CD#DATA_DATE。'),
  ('ORGAN_TYPE', 'ORGAN_TYPE', 'string', false, 'KPI表机构类型 1=bom 2=mova。'),
  ('CURR_CD', 'CURR_CD', 'string', false, '币种代码。'),
  ('DATA_DATE', 'DATA_DATE', 'string', false, '数据日期。格式为YYYYMMDD。'),
  ('NOW_UPD_DATE', 'NOW_UPD_DATE', 'string', false, 'KPI表更新时间。');
-- 注: semantic_dimension 无 UNIQUE 约束；脚本开头已 TRUNCATE 故可重复执行。

-- ============================================================================
-- 第四部分：业务指标 (semantic_metric) — 本体 KPI 与取值列
-- 对应 create_semantic_layer 中的 semantic_metric：calculation_formula(人类可读)、sql_snippet(Agent 执行)、unit
-- ============================================================================
INSERT INTO semantic_metric (name, calculation_formula, sql_snippet, unit, llm_context)
VALUES
  ('本外币公司存款日均余额', 'SUM(INDEX7) WHERE CURR_CD=''994''', 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX7 AS value FROM das_kpi_fn_all_3 WHERE CURR_CD = ''994''', '元', '本外币公司存款日均余额，curr_cd=994，值列INDEX7。'),
  ('人民币公司存款日均余额', 'SUM(INDEX7) WHERE CURR_CD=''001''', 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX7 FROM das_kpi_fn_all_3 WHERE CURR_CD = ''001''', '元', '人民币公司存款日均余额。'),
  ('外币公司存款日均余额', 'SUM(INDEX7) WHERE CURR_CD=''992''', 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX7 FROM das_kpi_fn_all_3 WHERE CURR_CD = ''992''', '元', '外币公司存款日均余额。'),
  ('公司定期存款日均余额', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX141 FROM das_kpi_fn_all_3', '元', '公司定期存款日均余额，值列INDEX141。'),
  ('公司活期存款日均余额', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX140 FROM das_kpi_fn_all_3', '元', '公司活期存款日均余额，值列INDEX140。'),
  ('法人理财', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX22 FROM das_kpi_fn_all_3', '元', '法人理财，值列INDEX22。'),
  ('本外币个人贷款日均余额', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX4 FROM das_kpi_fn_all_3', '元', '本外币个人贷款日均余额，值列INDEX4。'),
  ('个人住房贷款日均余额', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX148 FROM das_kpi_fn_all_3', '元', '个人住房贷款日均余额，值列INDEX148。'),
  ('个人消费贷款日均余额', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX149 FROM das_kpi_fn_all_3', '元', '个人消费贷款日均余额，值列INDEX149。'),
  ('个人经营性贷款日均余额', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX150 FROM das_kpi_fn_all_3', '元', '个人经营性贷款日均余额，值列INDEX150。'),
  ('营业收入', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX17 FROM das_kpi_fn_all_3', '元', '营业收入，值列INDEX17。'),
  ('手佣净收入', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX12 FROM das_kpi_fn_all_3', '元', '手佣净收入，值列INDEX12。'),
  ('利息净收入', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX11 FROM das_kpi_fn_all_3', '元', '利息净收入，值列INDEX11。'),
  ('各项贷款', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX133 FROM das_kpi_fn_all_3', '元', '各项贷款，值列INDEX133。'),
  ('各项存款', NULL, 'SELECT ORGAN_CODE, ORGAN_TYPE, CURR_CD, DATA_DATE, INDEX132 FROM das_kpi_fn_all_3', '元', '各项存款，值列INDEX132。')
ON CONFLICT (name) DO NOTHING;

-- ============================================================================
-- 第五部分：表关联路径 (edge_has_join) — 本体 relationships.join_on
-- 对应 create_semantic_layer 中的 edge_has_join：join_type、join_condition 模板、cardinality 防重复聚合
-- ============================================================================
INSERT INTO edge_has_join (source_entity_id, target_entity_id, join_type, join_condition, cardinality)
SELECT
  e1.entity_id,
  e2.entity_id,
  'INNER JOIN',
  'dam_par_organ.organ_code = index_name_rank_person.organ_code',
  '1:N'
FROM physical_entity e1, physical_entity e2
WHERE e1.table_name = 'dam_par_organ' AND e2.table_name = 'index_name_rank_person'
  AND NOT EXISTS (SELECT 1 FROM edge_has_join h WHERE h.source_entity_id = e1.entity_id AND h.target_entity_id = e2.entity_id);

INSERT INTO edge_has_join (source_entity_id, target_entity_id, join_type, join_condition, cardinality)
SELECT
  e1.entity_id,
  e2.entity_id,
  'INNER JOIN',
  'dam_par_organ.organ_code = index_name_rank_organ.organ_code',
  '1:N'
FROM physical_entity e1, physical_entity e2
WHERE e1.table_name = 'dam_par_organ' AND e2.table_name = 'index_name_rank_organ'
  AND NOT EXISTS (SELECT 1 FROM edge_has_join h WHERE h.source_entity_id = e1.entity_id AND h.target_entity_id = e2.entity_id);

INSERT INTO edge_has_join (source_entity_id, target_entity_id, join_type, join_condition, cardinality)
SELECT
  e1.entity_id,
  e2.entity_id,
  'INNER JOIN',
  'dam_par_organ.organ_code = das_kpi_fn_all_3.ORGAN_CODE',
  '1:N'
FROM physical_entity e1, physical_entity e2
WHERE e1.table_name = 'dam_par_organ' AND e2.table_name = 'das_kpi_fn_all_3'
  AND NOT EXISTS (SELECT 1 FROM edge_has_join h WHERE h.source_entity_id = e1.entity_id AND h.target_entity_id = e2.entity_id);

-- ============================================================================
-- 第六部分：维度归属 (edge_belongs_to) — 维度来自哪张物理表
-- 对应 create_semantic_layer 中的 edge_belongs_to：Dimension-BELONGS_TO-Entity，is_primary_source 标识主来源
-- 每个维度至少归属到其所在的物理表；主键/主来源表用 is_primary_source=true，外键或引用列用 false。
-- ============================================================================
-- 6.1 主归属：维度的主来源表 (is_primary_source = true)，与原始 schema 一致
INSERT INTO edge_belongs_to (source_dimension_id, target_entity_id, is_primary_source)
SELECT d.dimension_id, e.entity_id, true
FROM semantic_dimension d
CROSS JOIN physical_entity e
WHERE (d.physical_column IN ('organ_code','organ_level','organ_name','parent_code','data_date') AND e.table_name = 'dam_par_organ')
   OR (d.physical_column IN ('REPORT_ID','REPORT_NAME','REPORT_TAB','REPORT_NO','kpi_name','kpi_flag','kpi_code','kpi_attribute','prod_code','curr_cd','unit','index_no','index_num') AND e.table_name = 'all_report_desc')
   OR (d.physical_column IN ('id','KPI_NAME_ID','KPI_NAME','PARTY_ID','balance','MINUS_DATA','START_DATE','END_DATE','PARTY_NAME','CUST_DESC','CURR_TYPE','RANKNUM','UPD_LAST_DATE','ranknum','party_name','party_id','minus_data','start_date','end_date','cust_desc','curr_type') AND e.table_name = 'index_name_rank_person')
   OR (d.physical_column IN ('KPI_NAME_ID','KPI_NAME','PROD_CODE','CURR_TYPE','balance','MINUS_DATA','START_DATE','END_DATE','MPVSPROD_CODE','MPVSPROD_NAME','RANKNUM','UPD_LAST_DATE','ranknum','mpvsprod_name','curr_type') AND e.table_name = 'index_name_rank_organ')
   OR (d.physical_column IN ('all_key','ORGAN_CODE','ORGAN_TYPE','CURR_CD','DATA_DATE','NOW_UPD_DATE') AND e.table_name = 'das_kpi_fn_all_3')
ON CONFLICT (source_dimension_id, target_entity_id) DO NOTHING;

-- 6.2 从属归属：维度在其它表中作为外键或引用列 (is_primary_source = false)
-- ORGAN_CODE：主来源 das_kpi_fn_all_3，在客户/产品排名表中为机构编码
INSERT INTO edge_belongs_to (source_dimension_id, target_entity_id, is_primary_source)
SELECT d.dimension_id, e.entity_id, false
FROM semantic_dimension d
CROSS JOIN physical_entity e
WHERE d.physical_column = 'ORGAN_CODE' AND e.table_name IN ('index_name_rank_person', 'index_name_rank_organ')
ON CONFLICT (source_dimension_id, target_entity_id) DO NOTHING;

-- organ_code：主来源 dam_par_organ，排名表若用小写 organ_code 则从属
INSERT INTO edge_belongs_to (source_dimension_id, target_entity_id, is_primary_source)
SELECT d.dimension_id, e.entity_id, false
FROM semantic_dimension d
CROSS JOIN physical_entity e
WHERE d.physical_column = 'organ_code' AND e.table_name IN ('index_name_rank_person', 'index_name_rank_organ')
ON CONFLICT (source_dimension_id, target_entity_id) DO NOTHING;

-- kpi_name：主来源为 all_report_desc，在排名表中为引用列
INSERT INTO edge_belongs_to (source_dimension_id, target_entity_id, is_primary_source)
SELECT d.dimension_id, e.entity_id, false
FROM semantic_dimension d
CROSS JOIN physical_entity e
WHERE d.physical_column = 'kpi_name' AND e.table_name IN ('index_name_rank_person', 'index_name_rank_organ')
ON CONFLICT (source_dimension_id, target_entity_id) DO NOTHING;

-- ============================================================================
-- 第七部分：指标加工 (edge_computes) — KPI 来自 das_kpi_fn_all_3
-- 对应 create_semantic_layer 中的 edge_computes：Entity-COMPUTES-Metric，compute_method 为 Direct_Extract
-- ============================================================================
INSERT INTO edge_computes (source_entity_id, target_metric_id, compute_method)
SELECT e.entity_id, m.metric_id, 'Direct_Extract'
FROM physical_entity e
JOIN semantic_metric m ON m.name IN (
  '本外币公司存款日均余额','人民币公司存款日均余额','外币公司存款日均余额',
  '公司定期存款日均余额','公司活期存款日均余额','法人理财',
  '本外币个人贷款日均余额','个人住房贷款日均余额','个人消费贷款日均余额','个人经营性贷款日均余额',
  '营业收入','手佣净收入','利息净收入','各项贷款','各项存款'
)
WHERE e.table_name = 'das_kpi_fn_all_3'
ON CONFLICT (source_entity_id, target_metric_id) DO NOTHING;

-- ============================================================================
-- 第八部分：术语属性 (edge_has_attribute) — 术语与维度关联（示例）
-- 对应 create_semantic_layer 中的 edge_has_attribute：Term-HAS_ATTRIBUTE-Dimension，weight 辅助多维分析
-- ============================================================================
INSERT INTO edge_has_attribute (source_term_id, target_dimension_id, weight, llm_context)
SELECT t.term_id, d.dimension_id, 1, '机构主键'
FROM semantic_term t, semantic_dimension d
WHERE t.name = '机构' AND d.physical_column = 'organ_code'
ON CONFLICT (source_term_id, target_dimension_id) DO NOTHING;

INSERT INTO edge_has_attribute (source_term_id, target_dimension_id, weight, llm_context)
SELECT t.term_id, d.dimension_id, 1, '指标编码'
FROM semantic_term t, semantic_dimension d
WHERE t.name = '指标描述' AND d.physical_column = 'kpi_code'
ON CONFLICT (source_term_id, target_dimension_id) DO NOTHING;

INSERT INTO edge_has_attribute (source_term_id, target_dimension_id, weight, llm_context)
SELECT t.term_id, d.dimension_id, 1, '客户名'
FROM semantic_term t, semantic_dimension d
WHERE t.name = '客户' AND d.physical_column = 'party_name'
ON CONFLICT (source_term_id, target_dimension_id) DO NOTHING;

INSERT INTO edge_has_attribute (source_term_id, target_dimension_id, weight, llm_context)
SELECT t.term_id, d.dimension_id, 1, '产品名称'
FROM semantic_term t, semantic_dimension d
WHERE t.name = '产品' AND d.physical_column IN ('MPVSPROD_NAME', 'mpvsprod_name')
ON CONFLICT (source_term_id, target_dimension_id) DO NOTHING;

INSERT INTO edge_has_attribute (source_term_id, target_dimension_id, weight, llm_context)
SELECT t.term_id, d.dimension_id, 1, '指标名称'
FROM semantic_term t, semantic_dimension d
WHERE t.name = '指标描述' AND d.physical_column = 'kpi_name'
ON CONFLICT (source_term_id, target_dimension_id) DO NOTHING;

INSERT INTO edge_has_attribute (source_term_id, target_dimension_id, weight, llm_context)
SELECT t.term_id, d.dimension_id, 1, '机构编码(KPI/排名表)'
FROM semantic_term t, semantic_dimension d
WHERE t.name = '机构' AND d.physical_column = 'ORGAN_CODE'
ON CONFLICT (source_term_id, target_dimension_id) DO NOTHING;

-- 完成
SELECT 'insert_semantic_layer_from_ontology.sql 执行完成.' AS message;
