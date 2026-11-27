"""AC1：告警规则不少于 20 条，规则文件经规则校验工具检查无语法错误（附输出）。"""

import io
from contextlib import redirect_stdout

from alerting.validator import MANDATED, main as validator_main
from conftest import load_rules


def test_ac1_rule_count_at_least_20():
    rules = load_rules()
    assert len(rules) >= 20, f"规则只有 {len(rules)} 条，少于 20 条"


def test_ac1_validator_passes():
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = validator_main()
    out = buf.getvalue()
    assert code == 0, f"校验器未通过：{out}"
    assert out.startswith("VALIDATOR: PASS")


def test_ac1_each_rule_complete():
    for rule in load_rules():
        name = rule.get("alert", "")
        assert rule.get("expr"), f"{name}: 缺表达式"
        assert rule.get("for") is not None, f"{name}: 缺持续时间"
        assert rule.get("labels", {}).get("severity") in ("critical", "warning", "info"), f"{name}: 级别非法"
        for field in ("summary", "description", "notify_role", "runbook"):
            assert rule.get("annotations", {}).get(field), f"{name}: 缺 {field}"


def test_ac1_mandated_thresholds():
    by_name = {r.get("alert"): r for r in load_rules()}
    for name, (needle, duration, severity) in MANDATED.items():
        rule = by_name.get(name)
        assert rule is not None, f"缺必含规则：{name}"
        assert needle in str(rule.get("expr", "")), f"{name}: 表达式缺阈值 {needle!r}"
        assert str(rule.get("for")) == duration, f"{name}: 持续时间应为 {duration}"
        assert rule.get("labels", {}).get("severity") == severity, f"{name}: 级别应为 {severity}"


def test_ac1_severity_level_mapping():
    mapping = {"critical": "P0", "warning": "P1", "info": "P2"}
    for rule in load_rules():
        severity = rule["labels"]["severity"]
        assert rule["labels"]["level"] == mapping[severity], rule.get("alert")
