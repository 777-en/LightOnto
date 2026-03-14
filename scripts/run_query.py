#!/usr/bin/env python3
"""
执行查询脚本（SELECT 等），并输出结果。
用法:
  python scripts/run_query.py -c "SELECT 1"
  python scripts/run_query.py -c "SELECT * FROM users LIMIT 10"
  python scripts/run_query.py -f query.sql
  python scripts/run_query.py -f query.sql -o csv   # CSV 打印到终端
  python scripts/run_query.py -f query.sql -o csv -O result.csv   # CSV 写入文件

环境变量: PG_CONTAINER, PGUSER, PGDATABASE（同 run_ddl.py）
"""
import argparse
import os
import subprocess
import sys
import time

CONTAINER = os.environ.get("PG_CONTAINER", "postgres-demo")
USER = os.environ.get("PGUSER", "postgres")
DB = os.environ.get("PGDATABASE", "postgres")


def run_query(query: str, csv: bool = False, out_file: str | None = None) -> int:
    """执行一条 SQL，打印到 stdout 或写入 out_file，返回 exit code。"""
    cmd = [
        "docker", "exec", "-i", CONTAINER,
        "psql", "-U", USER, "-d", DB,
        "-v", "ON_ERROR_STOP=1",
    ]
    if csv:
        cmd.extend(["-A", "-F", ","])
    proc = subprocess.run(
        cmd,
        input=query.encode("utf-8"),
        capture_output=True,
    )
    out = proc.stdout.decode("utf-8", errors="replace") if proc.stdout else ""
    err = proc.stderr.decode("utf-8", errors="replace") if proc.stderr else ""
    if out_file and out:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(out)
    elif out:
        print(out, end="")
    if err:
        print(err, file=sys.stderr)
    return proc.returncode


def run_query_file(path: str, csv: bool = False, out_file: str | None = None) -> int:
    """执行 SQL 文件，打印到 stdout 或写入 out_file，返回 exit code。"""
    with open(path, "rb") as f:
        cmd = [
            "docker", "exec", "-i", CONTAINER,
            "psql", "-U", USER, "-d", DB,
            "-v", "ON_ERROR_STOP=1",
        ]
        if csv:
            cmd.extend(["-A", "-F", ","])
        proc = subprocess.run(
            cmd,
            stdin=f,
            capture_output=True,
        )
    out = proc.stdout.decode("utf-8", errors="replace") if proc.stdout else ""
    err = proc.stderr.decode("utf-8", errors="replace") if proc.stderr else ""
    if out_file and out:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(out)
    elif out:
        print(out, end="")
    if err:
        print(err, file=sys.stderr)
    return proc.returncode


def main():
    parser = argparse.ArgumentParser(
        description="对 Docker PostgreSQL 执行查询并输出结果。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("-c", "--query", help="要执行的 SQL 字符串")
    group.add_argument("-f", "--file", help="要执行的 .sql 文件路径")
    parser.add_argument(
        "-o", "--output",
        choices=["table", "csv"],
        default="table",
        help="输出格式: table（默认）或 csv",
    )
    parser.add_argument(
        "-O", "--out-file",
        metavar="FILE",
        help="将结果写入指定文件（不写则打印到终端）",
    )
    args = parser.parse_args()

    csv = args.output == "csv"
    out_file = args.out_file

    t0 = time.perf_counter()
    if args.query:
        code = run_query(args.query, csv=csv, out_file=out_file)
    else:
        if not os.path.isfile(args.file):
            print(f"File not found: {args.file}", file=sys.stderr)
            sys.exit(1)
        code = run_query_file(args.file, csv=csv, out_file=out_file)
    elapsed = time.perf_counter() - t0

    print(f"执行耗时: {elapsed:.3f}s", file=sys.stderr)
    sys.exit(code)


if __name__ == "__main__":
    main()
