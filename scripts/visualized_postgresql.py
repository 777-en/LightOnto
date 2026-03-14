import psycopg2
from pyvis.network import Network

def visualize_semantic_layer():
    # 1. 连接您的 PostgreSQL 数据库
    conn = psycopg2.connect(
        dbname="icbc_db", 
        user="your_user", 
        password="your_password", 
        host="localhost"
    )
    cursor = conn.cursor()

    # 2. 初始化交互式网络图 (暗色主题更酷炫，且支持物理碰撞引擎)
    net = Network(height="800px", width="100%", bgcolor="#222222", font_color="white", directed=True)
    # 开启物理引擎，让节点自动弹开，防止重叠
    net.barnes_hut(gravity=-8000, central_gravity=0.3, spring_length=150)

    print("正在拉取点表数据...")
    
    # 3. 拉取【物理实体表】作为蓝色节点
    cursor.execute("SELECT entity_id, table_name, layer, llm_context FROM physical_entity WHERE status='Active'")
    for row in cursor.fetchall():
        # title 属性会在鼠标悬浮时显示，非常适合展示 llm_context
        hover_text = f"分层: {row[2]}\n描述: {row[3]}"
        net.add_node(str(row[0]), label=row[1], title=hover_text, color="#87CEEB", shape="box")

    # 4. 拉取【业务指标表】作为橙色节点
    cursor.execute("SELECT metric_id, name, sql_snippet FROM semantic_metric WHERE status='Active'")
    for row in cursor.fetchall():
        hover_text = f"SQL逻辑: {row[2]}"
        net.add_node(str(row[0]), label=row[1], title=hover_text, color="#FFA07A", shape="ellipse")

    # 5. 拉取【业务维度表】作为绿色节点
    cursor.execute("SELECT dimension_id, name, physical_column FROM semantic_dimension WHERE status='Active'")
    for row in cursor.fetchall():
        hover_text = f"物理列: {row[2]}"
        net.add_node(str(row[0]), label=row[1], title=hover_text, color="#98FB98", shape="dot")

    print("正在拉取边表关联关系...")

    # 6. 拉取【表关联路径】(HAS_JOIN) 作为白色连线
    cursor.execute("SELECT source_entity_id, target_entity_id, join_type, join_condition FROM edge_has_join WHERE status='Active'")
    for row in cursor.fetchall():
        hover_text = f"条件: {row[3]}"
        net.add_edge(str(row[0]), str(row[1]), title=hover_text, label=row[2], color="#FFFFFF", arrows="to")

    # 7. 拉取【指标血缘加工】(COMPUTES) 作为金色连线
    cursor.execute("SELECT source_entity_id, target_metric_id, compute_method FROM edge_computes WHERE status='Active'")
    for row in cursor.fetchall():
        net.add_edge(str(row[0]), str(row[1]), title=row[2], label="COMPUTES", color="#FFD700", arrows="to")

    # 8. 拉取【维度归属映射】(BELONGS_TO) 作为浅绿色连线
    cursor.execute("SELECT source_dimension_id, target_entity_id FROM edge_belongs_to WHERE status='Active'")
    for row in cursor.fetchall():
        net.add_edge(str(row[0]), str(row[1]), label="BELONGS_TO", color="#ADFF2F", arrows="to")

    # 9. 生成并保存 HTML 文件
    output_file = "semantic_layer_graph.html"
    net.save_graph(output_file)
    print(f"✅ 图谱已生成！请在浏览器中双击打开文件: {output_file}")

    cursor.close()
    conn.close()

if __name__ == "__main__":
    visualize_semantic_layer()