#!/usr/bin/env python3
"""
执行指定文件夹中所有 .sql 文件。

用法:
  python scripts/run_sql_folder.py /path/to/sql/folder [连接参数]
  python scripts/run_sql_folder.py definitions --url "mysql+pymysql://user:pass@localhost:3306/"
  python scripts/run_sql_folder.py definitions --host localhost -u root -p
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import pymysql
except ImportError:
    print("请先安装 pymysql: pip install pymysql", file=sys.stderr)
    sys.exit(1)


def parse_url(url: str) -> dict:
    """从 mysql+pymysql://user:password@host:port/database 解析连接参数。"""
    # 去掉 mysql+pymysql:// 前缀
    m = re.match(r"mysql\+pymysql://([^/]+)@([^/]+)/(.*)?", url)
    if not m:
        raise ValueError("URL 格式应为 mysql+pymysql://user:password@host:port/database")
    user_part, host_part, database = m.group(1), m.group(2), (m.group(3) or "").rstrip("/")
    if ":" in user_part:
        user, password = user_part.rsplit(":", 1)
    else:
        user, password = user_part, ""
    if ":" in host_part:
        host, port = host_part.rsplit(":", 1)
        try:
            port = int(port)
        except ValueError:
            port = 3306
    else:
        host, port = host_part, 3306
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": database or None,
        "charset": "utf8mb4",
    }


def split_sql_statements(sql: str) -> list[str]:
    """将 SQL 文本按分号拆成多条语句，忽略引号内的分号。"""
    statements = []
    current: list[str] = []
    in_single, in_double = False, False
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c == "'" and not in_double:
            in_single = not in_single
            current.append(c)
            i += 1
        elif c == '"' and not in_single:
            in_double = not in_double
            current.append(c)
            i += 1
        elif c == ";" and not in_single and not in_double:
            stmt = "".join(current).strip()
            if stmt and not stmt.startswith("--"):
                statements.append(stmt)
            current = []
            i += 1
        else:
            current.append(c)
            i += 1
    stmt = "".join(current).strip()
    if stmt and not stmt.startswith("--"):
        statements.append(stmt)
    return statements


def run_sql_file(cursor, path: Path, dry_run: bool) -> tuple[bool, str | None]:
    """执行单个 .sql 文件。返回 (成功, 错误信息)。"""
    sql = path.read_text(encoding="utf-8", errors="replace")
    # 去掉 BOM 和末尾空白
    sql = sql.lstrip("\ufeff").strip()
    if not sql:
        return True, None

    if dry_run:
        return True, None

    statements = split_sql_statements(sql)
    try:
        for stmt in statements:
            stmt = stmt.strip()
            if not stmt or stmt.startswith("--"):
                continue
            cursor.execute(stmt)
        return True, None
    except Exception as e:
        return False, str(e)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="执行指定文件夹中所有 .sql 文件（按文件名排序）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "folder",
        type=Path,
        help="存放 .sql 文件的文件夹路径",
    )
    parser.add_argument(
        "--url",
        metavar="URL",
        help="连接 URL，例如 mysql+pymysql://user:password@localhost:3306/database",
    )
    parser.add_argument(
        "--host",
        default="localhost",
        help="MySQL 主机（使用 --url 时无效）",
    )
    parser.add_argument(
        "-P", "--port",
        type=int,
        default=3306,
        help="MySQL 端口（默认 3306）",
    )
    parser.add_argument(
        "-u", "--user",
        default="root",
        help="MySQL 用户名",
    )
    parser.add_argument(
        "-p", "--password",
        default="",
        help="MySQL 密码（可省略，会提示输入）",
    )
    parser.add_argument(
        "-D", "--database",
        default=None,
        help="默认数据库（可选；若 .sql 内有 USE database 可不指定）",
    )
    parser.add_argument(
        "--pattern",
        default="*.sql",
        help="文件名匹配模式（默认 *.sql）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅列出将要执行的文件，不实际执行",
    )
    args = parser.parse_args()

    folder = args.folder.resolve()
    if not folder.is_dir():
        print(f"错误: 不是文件夹或不存在: {folder}", file=sys.stderr)
        return 1

    sql_files = sorted(folder.glob(args.pattern))
    if not sql_files:
        print(f"未在 {folder} 中找到匹配 '{args.pattern}' 的文件", file=sys.stderr)
        return 1

    if args.url:
        try:
            kwargs = parse_url(args.url)
        except ValueError as e:
            print(f"错误: {e}", file=sys.stderr)
            return 1
    else:
        kwargs = {
            "host": args.host,
            "port": args.port,
            "user": args.user,
            "password": args.password or None,
            "database": args.database,
            "charset": "utf8mb4",
        }
        if kwargs["password"] is None and not args.dry_run:
            import getpass
            kwargs["password"] = getpass.getpass("MySQL password: ")

    if args.dry_run:
        print(" dry-run：将执行以下文件（按顺序）:")
        for f in sql_files:
            print(f"  - {f.name}")
        return 0

    try:
        conn = pymysql.connect(**kwargs)
    except Exception as e:
        print(f"连接失败: {e}", file=sys.stderr)
        return 1

    ok = 0
    fail = 0
    with conn:
        with conn.cursor() as cur:
            for path in sql_files:
                success, err = run_sql_file(cur, path, dry_run=False)
                if success:
                    ok += 1
                    print(f" OK  {path.name}")
                else:
                    fail += 1
                    print(f" FAIL {path.name}: {err}", file=sys.stderr)
        conn.commit()

    print(f"\n完成: 成功 {ok}, 失败 {fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
