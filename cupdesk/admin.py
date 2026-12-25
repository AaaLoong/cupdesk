"""只从受控的主机终端或管道初始化／重置账号。"""

import argparse
import sys
from getpass import getpass
from pathlib import Path

from .accounts import ROLES, Accounts, username
from .storage import import_json


def main():
    parser = argparse.ArgumentParser(prog="python -m cupdesk.admin")
    parser.add_argument("--data", required=True, type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ["create", "reset"]:
        p = commands.add_parser(action)
        p.add_argument("name")
        p.add_argument("--stdin", action="store_true", help="从受保护的管道读取一行密码")
        if action == "create":
            p.add_argument("--role", choices=ROLES, default="admin")
    commands.add_parser("import-json").add_argument("source", type=Path)
    args = parser.parse_args()
    if not args.data.is_absolute():
        parser.error("请使用绝对路径。")
    accounts = Accounts(args.data)
    if args.action == "import-json":
        import_json(args.source, args.data / "CUP-450.sqlite3")
        print("已导入到 CUP-450。")
        return
    name = username(args.name)
    if args.stdin:
        secret = sys.stdin.readline().rstrip("\r\n")
    else:
        secret = getpass("输入密码（至少 14 个字符） ")
        if secret != getpass("再次输入密码 "):
            parser.error("两次密码不一致。")
    try:
        if args.action == "create":
            accounts.add(name, secret, args.role)
        else:
            accounts.change_password(name, None, secret)
    except (ValueError, KeyError) as exc:
        parser.error(str(exc))
    print("账号已更新。")


if __name__ == "__main__":
    main()
