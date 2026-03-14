#!/usr/bin/env bash
# 使用官方 Apache AGE 镜像安装 AGE 扩展（会替换现有的 postgres-demo 容器）
# 用法: bash scripts/install_age_docker.sh  或  chmod +x scripts/install_age_docker.sh && ./scripts/install_age_docker.sh
# PG 18+ 镜像要求挂载到 /var/lib/postgresql（父目录），并使用独立 volume，避免与旧版 data 目录冲突。

set -e

CONTAINER_NAME="${PG_CONTAINER:-postgres-demo}"
PG_USER="${PGUSER:-postgres}"
PG_PASSWORD="${POSTGRES_PASSWORD:-postgres}"
PG_DB="${PGDATABASE:-postgres}"
# PG 18+ 使用父目录挂载；独立 volume 避免与旧 postgres_data 冲突
VOLUME_NAME="${PG_VOLUME:-postgres_age_data}"
MOUNT_PATH="/var/lib/postgresql"

echo "停止并删除现有容器 ${CONTAINER_NAME}（若存在）..."
docker stop "$CONTAINER_NAME" 2>/dev/null || true
docker rm "$CONTAINER_NAME" 2>/dev/null || true

echo "拉取 Apache AGE 官方镜像 apache/age:latest ..."
docker pull apache/age:latest

echo "启动 Apache AGE 容器（volume=${VOLUME_NAME} 挂载到 ${MOUNT_PATH}）..."
docker run -d \
  --name "$CONTAINER_NAME" \
  -e POSTGRES_USER="$PG_USER" \
  -e POSTGRES_PASSWORD="$PG_PASSWORD" \
  -e POSTGRES_DB="$PG_DB" \
  -p 5432:5432 \
  -v "${VOLUME_NAME}:${MOUNT_PATH}" \
  apache/age:latest

echo "等待 PostgreSQL 就绪..."
sleep 5

echo "验证 AGE 扩展..."
docker exec "$CONTAINER_NAME" psql -U "$PG_USER" -d "$PG_DB" -c "LOAD 'age'; SET search_path = ag_catalog, \"\$user\", public; SELECT * FROM ag_graph;" 2>/dev/null || true

echo "完成。连接信息: host=localhost port=5432 user=$PG_USER dbname=$PG_DB"
echo "在库中启用 AGE: LOAD 'age'; SET search_path = ag_catalog, \"\$user\", public;"
