"""本地触发测试（AC2 的实测脚本）。

真实动作，不用 mock 时间：
  1. 起一个本地测试服务（127.0.0.1 随机端口），探活一次确认存活；
  2. 起本地测试 webhook（127.0.0.1 随机端口），地址只存在于本进程内存；
  3. 人为停止测试服务，并在有上限的测试磁盘目录（默认 10 MB）里写文件，
     直到使用率超过 95%（只写测试目录，不碰真实磁盘）；
  4. 每 5 秒探活一次并量测试磁盘使用率，持续到两条规则的持续时间都满
     （探活失败 2 分钟、磁盘高于 95% 持续 5 分钟），约 5 分钟；
  5. 用 src/alerting/evaluator.py 评估快照，两条告警都触发后逐条 POST
     到测试 webhook，核对接收记录里两条都在；
  6. 清理测试磁盘目录，停掉两个本地服务。
通过条件：两条告警都送达测试 webhook（接收记录可查），退出 0；
任一条未送达退出 1。日志写 --log，接收记录写 --deliveries。
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402

from alerting.evaluator import evaluate_snapshot  # noqa: E402
from mock_webhook import start_server  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RULES_FILE = ROOT / "rules" / "alert-rules.yaml"
CAP_BYTES = 10 * 1024 * 1024  # 测试磁盘上限 10 MB


def utcnow() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class DummyServiceHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status": "ok"}')

    def log_message(self, *args):
        pass


def probe(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def disk_usage_ratio(test_disk: Path) -> float:
    used = sum(p.stat().st_size for p in test_disk.rglob("*") if p.is_file())
    return used / CAP_BYTES


def fill_test_disk(test_disk: Path, log) -> float:
    test_disk.mkdir(parents=True, exist_ok=True)
    (test_disk / "CAPACITY.txt").write_text(
        f"测试磁盘上限：{CAP_BYTES} 字节（10 MB）。只写本目录，不碰真实磁盘。\n",
        encoding="utf-8",
    )
    chunk = b"0" * (1024 * 1024)
    index = 0
    while disk_usage_ratio(test_disk) <= 0.95:
        (test_disk / f"fill-{index:02d}.bin").write_bytes(chunk)
        index += 1
        if index > 12:  # 护栏：超过上限仍未满 95% 即报错，不无限写
            raise RuntimeError("测试磁盘写满护栏触发")
    ratio = disk_usage_ratio(test_disk)
    log(f"[{utcnow()}] 测试磁盘已写满：使用率 {ratio:.1%}（上限 {CAP_BYTES} 字节）")
    return ratio


def main() -> int:
    parser = argparse.ArgumentParser(description="本地触发测试：停服务 + 写满测试磁盘")
    parser.add_argument("--log", default="evidence/trigger-test-20261127.log")
    parser.add_argument("--deliveries", default="evidence/mock-webhook-deliveries-20261127.jsonl")
    parser.add_argument("--test-disk-dir", default=".test-disk")
    args = parser.parse_args()
    log_path = (ROOT / args.log).resolve() if not Path(args.log).is_absolute() else Path(args.log)
    deliveries_path = (
        (ROOT / args.deliveries).resolve()
        if not Path(args.deliveries).is_absolute()
        else Path(args.deliveries)
    )
    test_disk = (ROOT / args.test_disk_dir).resolve()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []

    def log(msg: str) -> None:
        lines.append(msg)
        print(msg, flush=True)

    rules = []
    for group in yaml.safe_load(RULES_FILE.read_text(encoding="utf-8")).get("groups", []):
        rules.extend(group.get("rules", []))
    service = ThreadingHTTPServer(("127.0.0.1", 0), DummyServiceHandler)
    threading.Thread(target=service.serve_forever, daemon=True).start()
    service_url = f"http://127.0.0.1:{service.server_address[1]}/healthz"
    webhook = start_server(0, deliveries_path)
    webhook_url = f"http://127.0.0.1:{webhook.server_address[1]}/alert"
    log(f"[{utcnow()}] 测试服务已启动：{service_url}，探活结果={probe(service_url)}")
    log(f"[{utcnow()}] 测试 webhook 已启动：{webhook_url}（地址只在进程内存，不进配置文件）")
    if deliveries_path.exists():
        deliveries_path.unlink()
    try:
        ratio = fill_test_disk(test_disk, log)
        service.shutdown()
        service.server_close()
        stopped_at = time.monotonic()
        log(f"[{utcnow()}] 人为停止测试服务，开始计时（探活失败须满 2 分钟，磁盘高于 95% 须满 5 分钟）")
        fired: list[str] = []
        while True:
            elapsed = time.monotonic() - stopped_at
            ok = probe(service_url)
            ratio = disk_usage_ratio(test_disk)
            snapshot = {
                "probe_success": 1 if ok else 0,
                "probe_fail_seconds": elapsed,
                "disk_usage_ratio": ratio,
                "disk_high_seconds": elapsed,
            }
            fired = evaluate_snapshot(rules, snapshot)
            log(
                f"[{utcnow()}] t+{elapsed:5.0f}s 探活={'成功' if ok else '失败'} "
                f"磁盘={ratio:.1%} 已触发={fired}"
            )
            if len(fired) >= 2:
                break
            if elapsed > 400:
                log(f"[{utcnow()}] 超时：400 秒内两条告警未同时触发，已触发={fired}")
                log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                return 1
            time.sleep(5)
        log(f"[{utcnow()}] 两条告警触发：{fired}")
        for name in fired:
            rule = next(r for r in rules if r.get("alert") == name)
            payload = {
                "alert": name,
                "severity": rule["labels"]["severity"],
                "summary": rule["annotations"]["summary"],
                "fired_at": utcnow(),
                "test": "trigger-test-20261127",
            }
            req = urllib.request.Request(
                webhook_url,
                data=json.dumps(payload, ensure_ascii=False).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                log(f"[{utcnow()}] 已送达测试 webhook：{name}（HTTP {resp.status}）")
        time.sleep(1)
        delivered = [json.loads(line) for line in deliveries_path.read_text(encoding="utf-8").splitlines()]
        names = [d["payload"]["alert"] for d in delivered]
        log(f"[{utcnow()}] 测试 webhook 接收记录：{names}")
        if sorted(names) != sorted(fired):
            log(f"[{utcnow()}] 失败：送达记录与触发列表不一致")
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return 1
        log(f"[{utcnow()}] TRIGGER TEST: PASS（{len(fired)} 条告警触发并送达测试 webhook）")
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return 0
    finally:
        webhook.shutdown()
        for path in sorted(test_disk.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
        for path in sorted(test_disk.rglob("*"), reverse=True):
            if path.is_dir():
                path.rmdir()
        if test_disk.exists():
            test_disk.rmdir()
        log(f"[{utcnow()}] 已清理测试磁盘目录")


if __name__ == "__main__":
    raise SystemExit(main())
