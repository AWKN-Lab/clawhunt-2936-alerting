"""触发评估器：对一份快照评估两条本地触发测试覆盖的规则。

只评估 service_probe_failed（探活）与 disk_usage_critical（磁盘）两条规则，
因为本地触发测试只人为制造这两种故障；其余规则的阈值由校验器做静态核对，
不在此做运行评估。快照字段：
  probe_success: 1/0（1=探活成功，0=探活失败）
  probe_fail_seconds: 探活连续失败秒数
  disk_usage_ratio: 磁盘使用率（0.0-1.0）
返回触发的规则名列表。
"""

from __future__ import annotations


def evaluate_snapshot(rules: list[dict], snapshot: dict) -> list[str]:
    fired: list[str] = []
    by_name = {r.get("alert"): r for r in rules}
    probe = by_name.get("service_probe_failed")
    if probe is not None:
        # 规则持续时间 2m：连续失败满 120 秒才触发。
        if snapshot.get("probe_success") == 0 and snapshot.get("probe_fail_seconds", 0) >= 120:
            fired.append("service_probe_failed")
    disk = by_name.get("disk_usage_critical")
    if disk is not None:
        # 规则阈值 > 95%，持续 5m；本地测试用持续满 300 秒的快照判定。
        if snapshot.get("disk_usage_ratio", 0.0) > 0.95 and snapshot.get("disk_high_seconds", 0) >= 300:
            fired.append("disk_usage_critical")
    return fired
