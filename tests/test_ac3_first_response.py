"""AC3：每条 critical 告警都写有首个 5 分钟的响应动作。"""

from conftest import ROOT, load_rules


def test_ac3_every_critical_has_first_response_row():
    actions = (ROOT / "docs" / "first-response-actions.md").read_text(encoding="utf-8")
    assert "首个 5 分钟" in actions
    criticals = [r for r in load_rules() if r["labels"]["severity"] == "critical"]
    assert len(criticals) == 7, f"critical 规则应为 7 条，实为 {len(criticals)}"
    for rule in criticals:
        assert rule["alert"] in actions, f"critical 规则 {rule['alert']} 在响应动作表里没有对应行"


def test_ac3_login_spike_goes_to_security():
    actions = (ROOT / "docs" / "first-response-actions.md").read_text(encoding="utf-8")
    assert "转安全值班" in actions
    login_line = next(line for line in actions.splitlines() if "login_failure_spike" in line)
    assert "安全值班" in login_line


def test_ac3_runbook_anchor_exists_for_every_rule():
    runbooks = (ROOT / "docs" / "runbooks.md").read_text(encoding="utf-8")
    for rule in load_rules():
        anchor = rule["annotations"]["runbook"].split("#", 1)[-1]
        assert f"## {anchor}" in runbooks, f"{rule['alert']}: runbook 锚点 #{anchor} 不存在"
