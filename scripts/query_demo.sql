WITH RECURSIVE lineage_graph AS (
    -- 起点：从第 1 层的第 1 个节点开始
    SELECT 
        node_id, 
        name, 
        1 AS depth,
        ARRAY[node_id] AS path_tracker -- 记录路径，为了给 LLM 组装 Context
    FROM demo_node
    WHERE node_id = 1

    UNION ALL

    -- 递归：顺着网状依赖往下找
    SELECT 
        next_node.node_id, 
        next_node.name, 
        lg.depth + 1,
        lg.path_tracker || next_node.node_id
    FROM lineage_graph lg
    JOIN demo_edge e ON lg.node_id = e.source_id
    JOIN demo_node next_node ON e.target_id = next_node.node_id
    -- 这里我们甚至没有加防死循环的限制，因为这个 DAG 本身没有环，但依然会爆炸
)
SELECT depth, count(*) as paths_at_this_depth
FROM lineage_graph
GROUP BY depth
ORDER BY depth;