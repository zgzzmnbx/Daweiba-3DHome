"""CLI helper for Mijia QR login and device capability scanning."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mijia import discover_catalog

DEFAULT_AUTH = ROOT / "local" / "mijia-auth.json"
DEFAULT_QR = ROOT / "local" / "mijia-qr.png"
DEFAULT_OUT = ROOT / "local" / "mijia-catalog.json"


def _require_mijia():
    try:
        from mijiaAPI import LoginError, mijiaAPI
        from qrcode import QRCode
    except ImportError:
        print(
            "未检测到 mijiaAPI，请使用 .venv\\Scripts\\python.exe 运行本工具。",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return mijiaAPI, LoginError, QRCode


def cmd_login(args):
    mijiaAPI, LoginError, QRCode = _require_mijia()
    auth_path = Path(args.auth)
    qr_path = Path(args.qr)
    if args.force and auth_path.exists():
        api = mijiaAPI(auth_data_path=str(auth_path))
        api.auth_data = {}
    else:
        api = mijiaAPI(auth_data_path=str(auth_path))
        if auth_path.is_file():
            try:
                if api.available:
                    print(f"AUTH_OK: {auth_path}", flush=True)
                    return 0
            except Exception:
                pass

    try:
        login_data = api._get_qr_login_data()
    except Exception as exc:
        print(f"获取米家登录二维码失败：{exc}", file=sys.stderr)
        return 1

    if login_data.get("refreshed"):
        print(f"AUTH_OK: {auth_path}", flush=True)
        return 0

    login_url = login_data.get("loginUrl")
    if not login_url:
        print("米家未返回有效的二维码链接。", file=sys.stderr)
        return 1

    qr = QRCode(border=2, box_size=10)
    qr.add_data(login_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    qr_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(qr_path)
    print(f"QR_SAVED: {qr_path}", flush=True)
    print("请打开米家 App 扫描二维码并确认登录（约 2 分钟内有效）...", flush=True)

    try:
        api._complete_qr_login(login_data)
    except LoginError as exc:
        print(f"扫码登录未完成：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"扫码登录出错：{exc}", file=sys.stderr)
        return 1

    print(f"LOGIN_SUCCESS: {auth_path}", flush=True)
    return 0


def cmd_scan(args):
    mijiaAPI, _, _ = _require_mijia()
    auth_path = Path(args.auth)
    out_path = Path(args.out)
    if not auth_path.is_file():
        print(f"未找到米家认证文件：{auth_path}，请先运行 login 子命令扫码登录。", file=sys.stderr)
        return 2

    api = mijiaAPI(auth_data_path=str(auth_path))
    catalog_doc = discover_catalog(api, cache_dir=auth_path.parent / "spec-cache-raw")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(catalog_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    items = catalog_doc["catalog"]
    grouped = {}
    dids = set()
    for item in items:
        dids.add(item["did"])
        grouped.setdefault((item.get("home", ""), item.get("mijia_room", "")), []).append(item)

    print(f"共扫描到 {len(catalog_doc['homes'])} 个家庭、{len(dids)} 台设备、{len(items)} 条端点（已写入 {out_path}）")
    for (home_name, room_name), rows in sorted(grouped.items()):
        print(f"\n[{home_name} / {room_name}]")
        for row in rows:
            status = "在线" if row.get("online") else "离线"
            if row.get("supported"):
                caps = "·".join(row.get("cap_labels") or [])
                print(
                    f"  - {row['default_name']} | {status} | {row['kind']} ({caps}) | {row['model']} | key={row['key']}"
                )
            else:
                print(
                    f"  - {row['default_name']} | {status} | 不支持 ({row.get('reason', '')}) | {row['model']}"
                )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="聚龙湾米家直连配置工具")
    sub = parser.add_subparsers(dest="command", required=True)

    login_p = sub.add_parser("login", help="扫码登录米家账号")
    login_p.add_argument("--auth", default=str(DEFAULT_AUTH), help="认证文件保存路径")
    login_p.add_argument("--qr", default=str(DEFAULT_QR), help="登录二维码图片输出路径")
    login_p.add_argument("--force", action="store_true", help="忽略已有认证重新生成二维码")
    login_p.set_defaults(func=cmd_login)

    scan_p = sub.add_parser("scan", help="扫描米家家庭、设备列表与可映射端点")
    scan_p.add_argument("--auth", default=str(DEFAULT_AUTH), help="认证文件路径")
    scan_p.add_argument("--out", default=str(DEFAULT_OUT), help="设备目录 JSON 输出路径")
    scan_p.set_defaults(func=cmd_scan)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
