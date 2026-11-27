"""本地测试 webhook 接收器（只用于本地触发测试）。

把收到的每个 POST 原样追加成一行 JSON 到输出文件（含收到时间、路径、
请求体）。独立运行时：python3 scripts/mock_webhook.py --port 18080 --out FILE。
trigger_test.py 以库方式调用 start_server()。
只监听 127.0.0.1，不对外暴露；只用虚构测试数据。
"""

from __future__ import annotations

import argparse
import datetime
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def make_handler(out_path: Path):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - http.server 命名
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            try:
                payload = json.loads(body.decode("utf-8")) if body else None
            except (ValueError, UnicodeDecodeError):
                payload = {"_raw": body.decode("utf-8", "replace")}
            record = {
                "received_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "path": self.path,
                "payload": payload,
            }
            with out_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *args):  # 安静：不向 stdout 打访问日志
            pass

    return Handler


def start_server(port: int, out_path: Path) -> ThreadingHTTPServer:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(out_path))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main() -> int:
    parser = argparse.ArgumentParser(description="本地测试 webhook 接收器")
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    server = start_server(args.port, Path(args.out))
    print(f"MOCK WEBHOOK: listening on 127.0.0.1:{server.server_address[1]}, out={args.out}")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
