"""告警规则与通知路由校验器（规则校验工具）。

用法：PYTHONPATH=src python -m alerting
  或：python src/alerting/validator.py
检查：YAML 语法、规则数 >= 20、每条规则字段齐全、级别与问题分级对应、
12 类必含场景的阈值与持续时间、critical 告警的首个 5 分钟响应动作、
runbook 锚点、路由配置无明文 webhook（全部走环境变量）、分组聚合 5 分钟、
critical 重复提醒 15 分钟、维护窗口静默申请与到期自动恢复规则。
通过打印 VALIDATOR: PASS，失败打印 VALIDATOR: FAIL 并列出全部问题，退出非 0。
只用标准库 + PyYAML；只读虚构测试数据。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
RULES_FILE = ROOT / "rules" / "alert-rules.yaml"
ROUTING_FILE = ROOT / "config" / "notification-routing.yaml"
ACTIONS_FILE = ROOT / "docs" / "first-response-actions.md"
RUNBOOKS_FILE = ROOT / "docs" / "runbooks.md"
HANDBOOK_FILE = ROOT / "docs" / "alerting-handbook.md"
ENV_EXAMPLE_FILE = ROOT / ".env.example"

SEVERITY_TO_LEVEL = {"critical": "P0", "warning": "P1", "info": "P2"}

# 必含场景：规则名 -> （表达式须含子串，持续时间，级别）
MANDATED = {
    "service_probe_failed": ("== 0", "2m", "critical"),
    "http_5xx_rate_high": ("0.05", "5m", "critical"),
    "p95_latency_high": ("1.5", "10m", "warning"),
    "disk_usage_warning": ("0.85", "5m", "warning"),
    "disk_usage_critical": ("0.95", "5m", "critical"),
    "postgres_connections_high": ("0.8", "5m", "warning"),
    "postgres_replication_lag": ("60", "5m", "warning"),
    "backup_job_failed": ("backup_job_last_success == 0", "1m", "critical"),
    "cert_expiry_warning": ("14", "1h", "warning"),
    "queue_backlog_high": ("1000", "10m", "warning"),
    "ai_review_queue_backlog": ("200", "5m", "warning"),
    "login_failure_spike": ("login_failures_total", "5m", "critical"),
}


def load_yaml(path: Path, errors: list[str]):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        errors.append(f"{path.name}: YAML 语法错误：{exc}")
        return None


def check_rules(data, errors: list[str]) -> list[dict]:
    rules: list[dict] = []
    if not isinstance(data, dict):
        errors.append("alert-rules.yaml: 顶层不是 mapping")
        return rules
    for group in data.get("groups", []):
        rules.extend(group.get("rules", []))
    if len(rules) < 20:
        errors.append(f"规则数 {len(rules)} 条，少于 20 条")
    seen: set[str] = set()
    for rule in rules:
        name = rule.get("alert", "")
        if not name:
            errors.append("存在未写 alert 名称的规则")
            continue
        if name in seen:
            errors.append(f"规则名重复：{name}")
        seen.add(name)
        for field in ("expr", "for"):
            if field not in rule:
                errors.append(f"{name}: 缺字段 {field}")
        labels = rule.get("labels", {})
        severity = labels.get("severity")
        level = labels.get("level")
        if severity not in SEVERITY_TO_LEVEL:
            errors.append(f"{name}: 级别 {severity!r} 不在 critical/warning/info 内")
        elif SEVERITY_TO_LEVEL[severity] != level:
            errors.append(f"{name}: 级别 {severity} 应对应 {SEVERITY_TO_LEVEL[severity]}，实为 {level}")
        annotations = rule.get("annotations", {})
        for field in ("summary", "description", "notify_role", "runbook"):
            if not annotations.get(field):
                errors.append(f"{name}: 缺 annotations.{field}")
        runbook = annotations.get("runbook", "")
        if runbook and not runbook.startswith("docs/runbooks.md#"):
            errors.append(f"{name}: runbook 链接不是 docs/runbooks.md# 锚点：{runbook}")
    for name, (needle, duration, severity) in MANDATED.items():
        rule = next((r for r in rules if r.get("alert") == name), None)
        if rule is None:
            errors.append(f"缺必含规则：{name}")
            continue
        if needle not in str(rule.get("expr", "")):
            errors.append(f"{name}: 表达式缺阈值 {needle!r}")
        if str(rule.get("for")) != duration:
            errors.append(f"{name}: 持续时间应为 {duration}，实为 {rule.get('for')}")
        if rule.get("labels", {}).get("severity") != severity:
            errors.append(f"{name}: 级别应为 {severity}")
    login = next((r for r in rules if r.get("alert") == "login_failure_spike"), None)
    if login and login.get("annotations", {}).get("notify_role") != "安全值班":
        errors.append("login_failure_spike: 通知对象角色应为 安全值班")
    return rules


def check_runbooks_and_actions(rules: list[dict], errors: list[str]) -> None:
    runbooks = RUNBOOKS_FILE.read_text(encoding="utf-8")
    anchors = set(re.findall(r"^## (\S+)", runbooks, flags=re.M))
    for rule in rules:
        anchor = rule.get("annotations", {}).get("runbook", "").split("#", 1)[-1]
        if anchor and anchor not in anchors:
            errors.append(f"{rule.get('alert')}: runbook 锚点 #{anchor} 在 docs/runbooks.md 不存在")
    actions = ACTIONS_FILE.read_text(encoding="utf-8")
    for rule in rules:
        if rule.get("labels", {}).get("severity") == "critical":
            name = rule.get("alert", "")
            if name not in actions:
                errors.append(f"critical 规则 {name} 在首个 5 分钟响应动作表里没有对应行")
            if "5 分钟" not in actions:
                errors.append("响应动作表未写明首个 5 分钟")
                break


def _walk_strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _walk_strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_strings(item)


def check_routing(data, errors: list[str]) -> None:
    if data is not None:
        # 只查解析后的值，不查注释：注释里写 http:// 是说明文字，不是地址。
        for value in _walk_strings(data):
            for scheme in ("http://", "https://"):
                if scheme in value:
                    errors.append(f"notification-routing.yaml: 含明文地址 {scheme}，须全部改走环境变量")
    if data is None:
        return
    receivers = {r.get("name"): r for r in data.get("receivers", [])}
    for name, receiver in receivers.items():
        for key, value in receiver.items():
            if key in ("name", "phone_call_target_role"):
                continue
            if not (isinstance(value, str) and re.fullmatch(r"\$\{[A-Z_][A-Z0-9_]*\}", value)):
                errors.append(f"接收方 {name}: {key} 不是 ${{VAR}} 形式的环境变量占位符：{value!r}")
    env_vars = set(re.findall(r"^([A-Z_][A-Z0-9_]*)=$", ENV_EXAMPLE_FILE.read_text(encoding="utf-8"), flags=re.M))
    text = ROUTING_FILE.read_text(encoding="utf-8")
    for value in re.findall(r"\$\{([A-Z_][A-Z0-9_]*)\}", text):
        if value not in env_vars:
            errors.append(f"环境变量 {value} 在 .env.example 里没有列出")
    routes = {tuple(sorted(r.get("match", {}).items())): r for r in data.get("routes", [])}
    critical_route = next((r for r in data.get("routes", []) if r.get("match", {}).get("severity") == "critical"), None)
    warning_route = next((r for r in data.get("routes", []) if r.get("match", {}).get("severity") == "warning"), None)
    info_route = next((r for r in data.get("routes", []) if r.get("match", {}).get("severity") == "info"), None)
    if not critical_route or critical_route.get("receiver") != "duty-group-and-phone":
        errors.append("critical 路由接收方应为 duty-group-and-phone（值班群 + 电话）")
    if not warning_route or warning_route.get("receiver") != "duty-group-only":
        errors.append("warning 路由接收方应为 duty-group-only（只发值班群）")
    if not info_route or info_route.get("receiver") != "daily-digest":
        errors.append("info 路由接收方应为 daily-digest（汇入日报）")
    if critical_route and critical_route.get("repeat_interval") != "15m":
        errors.append("critical 重复提醒间隔应为 15 分钟")
    grouping = data.get("grouping", {})
    if grouping.get("group_interval") != "5m":
        errors.append("分组聚合间隔应为 5 分钟合并一次")
    silence = data.get("silence", {})
    if silence.get("max_duration") != "24h":
        errors.append("维护窗口静默最长应为 24 小时")
    if silence.get("auto_restore") is not True:
        errors.append("维护窗口静默须到期自动恢复")
    if silence.get("auto_restore_within") != "1m":
        errors.append("维护窗口静默到期后应在 1 分钟内恢复")
    if silence.get("forbid_global_silence_for_critical") is not True:
        errors.append("critical 告警不得被整站静默")
    handbook = HANDBOOK_FILE.read_text(encoding="utf-8")
    for needle in ("维护窗口静默", "申请流程", "到期自动恢复规则"):
        if needle not in handbook:
            errors.append(f"运维手册告警章节缺 {needle}")


def main() -> int:
    errors: list[str] = []
    rules_data = load_yaml(RULES_FILE, errors)
    routing_data = load_yaml(ROUTING_FILE, errors)
    rules = check_rules(rules_data, errors) if rules_data is not None else []
    if rules:
        check_runbooks_and_actions(rules, errors)
    check_routing(routing_data, errors)
    if errors:
        print("VALIDATOR: FAIL")
        for error in errors:
            print(f"  - {error}")
        return 1
    counts = {"critical": 0, "warning": 0, "info": 0}
    for rule in rules:
        counts[rule["labels"]["severity"]] += 1
    print(
        f"VALIDATOR: PASS ({len(rules)} rules: "
        f"{counts['critical']} critical, {counts['warning']} warning, {counts['info']} info)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
