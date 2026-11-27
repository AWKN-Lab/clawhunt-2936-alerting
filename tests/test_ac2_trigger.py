"""AC2：本地人为停止服务并写满测试磁盘，两条告警在设定时间内触发并送达测试 webhook（附日志）。

两层核对：
  1. 实测证据：setup.sh 跑过的 scripts/trigger_test.py 输出日志里有
     TRIGGER TEST: PASS，且 webhook 接收记录里两条告警都在；
  2. 快速复核（不等待真实 2 分钟/5 分钟）：用已满持续时间的快照调评估器，
     两条告警触发，并逐条 POST 到进程内测试 webhook，接收记录可查。
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from alerting.evaluator import evaluate_snapshot  # noqa: E402
from conftest import ROOT, load_rules  # noqa: E402
from mock_webhook import start_server  # noqa: E402


def test_ac2_trigger_evidence_log():
    log = ROOT / "evidence" / "trigger-test-20261127.log"
    assert log.exists(), "缺本地触发测试日志 evidence/trigger-test-20261127.log"
    text = log.read_text(encoding="utf-8")
    assert "TRIGGER TEST: PASS" in text, "触发测试日志未见 PASS"
    assert "人为停止测试服务" in text, "日志未见人为停止服务"
    assert "测试磁盘已写满" in text, "日志未见写满测试磁盘"
    assert "service_probe_failed" in text and "disk_usage_critical" in text


def test_ac2_webhook_delivery_log():
    deliveries = ROOT / "evidence" / "mock-webhook-deliveries-20261127.jsonl"
    assert deliveries.exists(), "缺 webhook 接收记录"
    names = [json.loads(line)["payload"]["alert"] for line in deliveries.read_text(encoding="utf-8").splitlines()]
    assert "service_probe_failed" in names, "接收记录缺探活告警"
    assert "disk_usage_critical" in names, "接收记录缺磁盘告警"


def test_ac2_fast_reevaluation_and_delivery():
    rules = load_rules()
    snapshot = {
        "probe_success": 0,
        "probe_fail_seconds": 180,  # 探活失败满 2 分钟
        "disk_usage_ratio": 0.97,
        "disk_high_seconds": 300,  # 磁盘高于 95% 满 5 分钟
    }
    fired = evaluate_snapshot(rules, snapshot)
    assert fired == ["service_probe_failed", "disk_usage_critical"], fired
    out = ROOT / "evidence" / "mock-webhook-deliveries-fast-check.jsonl"
    if out.exists():
        out.unlink()
    server = start_server(0, out)
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/alert"
        for name in fired:
            payload = {"alert": name, "severity": "critical", "test": "fast-check"}
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                assert resp.status == 200
        time.sleep(1)
        names = [json.loads(line)["payload"]["alert"] for line in out.read_text(encoding="utf-8").splitlines()]
        assert names == fired
    finally:
        server.shutdown()
        if out.exists():
            out.unlink()


def test_ac2_below_threshold_does_not_fire():
    rules = load_rules()
    snapshot = {
        "probe_success": 0,
        "probe_fail_seconds": 60,  # 只失败 1 分钟，未满 2 分钟
        "disk_usage_ratio": 0.90,  # 未到 95%
        "disk_high_seconds": 300,
    }
    assert evaluate_snapshot(rules, snapshot) == []
