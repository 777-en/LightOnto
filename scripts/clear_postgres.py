#!/usr/bin/env python3
"""
清空 PostgreSQL 数据库内容。
用法:
  python scripts/clear_postgres.py --yes              # 删除 public 下所有表/视图/序列等（保留空库）
  python scripts/clear_postgres.py --truncate --yes   # 只清空所有表数据，保留表结构

环境变量: PG_CONTAINER, PGUSER, PGDATABASE（同 run_ddl.py）
"""
import argparse
import os
import subprocess
import sys

CONTAINER = os.environ.get("PG_CONTAINER", "postgres-demo")
USER = os.environ.get("PGUSER", "postgres")
DB = os.environ.get("PGDATABASE", "postgres")

# 删除 public 下所有对象：表、视图、物化视图、序列、函数等
SQL_DROP_ALL = """
DO $$
DECLARE
  r RECORD;
BEGIN
  -- 物化视图
  FOR r IN (SELECT matviewname FROM pg_matviews WHERE schemaname = 'public') LOOP
    EXECUTE 'DROP MATERIALIZED VIEW IF EXISTS public.' || quote_ident(r.matviewname) || ' CASCADE';
  END LOOP;
  -- 普通视图
  FOR r IN (SELECT viewname FROM pg_views WHERE schemaname = 'public') LOOP
    EXECUTE 'DROP VIEW IF EXISTS public.' || quote_ident(r.viewname) || ' CASCADE';
  END LOOP;
  -- 表
  FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname = 'public') LOOP
    EXECUTE 'DROP TABLE IF EXISTS public.' || quote_ident(r.tablename) || ' CASCADE';
  END LOOP;
  -- 序列（独立于表的）
  FOR r IN (SELECT sequencename FROM pg_sequences WHERE schemaname = 'public') LOOP
    EXECUTE 'DROP SEQUENCE IF EXISTS public.' || quote_ident(r.sequencename) || ' CASCADE';
  END LOOP;
  -- 函数（排除扩展所属函数，如 uuid-ossp 的 uuid_nil()）
  FOR r IN (
    SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS args
    FROM pg_proc p
    JOIN pg_namespace n ON p.pronamespace = n.oid
    WHERE n.nspname = 'public'
      AND NOT EXISTS (
        SELECT 1 FROM pg_depend d
        WHERE d.objid = p.oid
          AND d.refclassid = 'pg_extension'::regclass
          AND d.deptype = 'e'
      )
  ) LOOP
    EXECUTE 'DROP FUNCTION IF EXISTS public.' || quote_ident(r.proname) || '(' || r.args || ') CASCADE';
  END LOOP;
END $$;
"""

# 只清空所有表数据，保留表结构
SQL_TRUNCATE_ALL = """
DO $$
DECLARE
  r RECORD;
  tbls TEXT := '';
BEGIN
  SELECT string_agg(quote_ident(tablename), ', ')
    INTO tbls
    FROM pg_tables
    WHERE schemaname = 'public';
  IF tbls IS NOT NULL AND tbls <> '' THEN
    EXECUTE 'TRUNCATE TABLE ' || tbls || ' RESTART IDENTITY CASCADE';
  END IF;
END $$;
"""


def run_sql(sql: str) -> int:
    proc = subprocess.run(
        ["docker", "exec", "-i", CONTAINER, "psql", "-U", USER, "-d", DB, "-v", "ON_ERROR_STOP=1"],
        input=sql.encode("utf-8"),
        capture_output=True,
    )
    if proc.stdout:
        print(proc.stdout.decode("utf-8", errors="replace"), end="")
    if proc.stderr:
        print(proc.stderr.decode("utf-8", errors="replace"), file=sys.stderr)
    return proc.returncode


def main():
    parser = argparse.ArgumentParser(
        description="清空 PostgreSQL 数据库中 public schema 的内容。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="只清空所有表数据（TRUNCATE），保留表结构",
    )
    parser.add_argument(
        "--yes", "-y",
        action="store_true",
        help="确认执行，不填则只做干跑（不执行）",
    )
    args = parser.parse_args()

    if not args.yes:
        print("未指定 --yes，不会执行。加上 --yes 或 -y 确认清空数据库。", file=sys.stderr)
        sys.exit(1)

    sql = SQL_TRUNCATE_ALL if args.truncate else SQL_DROP_ALL
    mode = "清空表数据（TRUNCATE）" if args.truncate else "删除所有对象（DROP）"
    print(f"执行: {mode} ...", file=sys.stderr)
    code = run_sql(sql)
    if code == 0:
        print("完成。", file=sys.stderr)
    sys.exit(code)


if __name__ == "__main__":
    main()
