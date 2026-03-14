#!/usr/bin/env python3
"""
批量执行 DDL 脚本。
用法:
  python scripts/run_ddl.py schema.sql
  python scripts/run_ddl.py ddl/   # 执行目录下所有 .sql，按文件名排序
  python scripts/run_ddl.py ddl/*.sql
"""
import os
import subprocess
import sys

CONTAINER = os.environ.get("PG_CONTAINER", "postgres-demo")
USER = os.environ.get("PGUSER", "postgres")
DB = os.environ.get("PGDATABASE", "postgres")


def run_sql_file(path: str) -> bool:
    """用 docker exec + psql 执行单个 SQL 文件。"""
    with open(path, "rb") as f:
        proc = subprocess.run(
            ["docker", "exec", "-i", CONTAINER, "psql", "-U", USER, "-d", DB],
            stdin=f,
            capture_output=True,
            text=False,
        )
    if proc.returncode != 0:
        print(proc.stderr.decode("utf-8", errors="replace"), file=sys.stderr)
        return False
    return True


def main():
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(1)

    paths = []
    for arg in sys.argv[1:]:
        if os.path.isfile(arg) and arg.endswith(".sql"):
            paths.append(arg)
        elif os.path.isdir(arg):
            paths.extend(
                sorted(os.path.join(arg, f) for f in os.listdir(arg) if f.endswith(".sql"))
            )

    if not paths:
        print("No .sql files found.", file=sys.stderr)
        sys.exit(1)

    for path in paths:
        print(f"Executing {path} ...")
        if not run_sql_file(path):
            print(f"Failed: {path}", file=sys.stderr)
            sys.exit(1)
    print("Done.")


if __name__ == "__main__":
    main()
