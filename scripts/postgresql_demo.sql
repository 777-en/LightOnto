-- 1. 清理之前的 15 层测试数据（如果表还未建，请先执行上一次的建表语句）
TRUNCATE TABLE demo_edge CASCADE;
TRUNCATE TABLE demo_node CASCADE;

-- 2. 插入 60 个节点 (分为 20 层，每层 3 个节点)
INSERT INTO demo_node (node_id, name)
SELECT id, 'Table_Layer_' || ((id-1)/3 + 1) || '_Idx_' || ((id-1)%3 + 1)
FROM generate_series(1, 60) AS id;

-- 3. 插入 171 条边 (19次跨层关联 * 9条边/次)
INSERT INTO demo_edge (source_id, target_id)
SELECT a.node_id, b.node_id
FROM demo_node a
JOIN demo_node b 
  ON ((b.node_id - 1) / 3) = ((a.node_id - 1) / 3) + 1;

-- 确保索引存在
CREATE INDEX IF NOT EXISTS idx_demo_edge_src ON demo_edge(source_id);