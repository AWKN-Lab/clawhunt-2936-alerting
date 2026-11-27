"""AC4：写明维护窗口静默的申请流程与到期自动恢复规则。"""

from conftest import ROOT, load_routing


def test_ac4_silence_rules_in_routing():
    silence = load_routing().get("silence", {})
    assert silence.get("max_duration") == "24h"
    assert silence.get("auto_restore") is True
    assert silence.get("auto_restore_within") == "1m"
    assert silence.get("retrigger_on_restore") is True
    assert silence.get("forbid_global_silence_for_critical") is True
    assert silence.get("approval_role") == "值班负责人"


def test_ac4_handbook_documents_application_and_auto_restore():
    handbook = (ROOT / "docs" / "alerting-handbook.md").read_text(encoding="utf-8")
    assert "申请流程" in handbook
    assert "到期自动恢复规则" in handbook
    assert "值班负责人审批" in handbook
    assert "到期后 1 分钟内恢复全部路由" in handbook
    assert "静默最长 24 小时" in handbook
    assert "不得被整站静默" in handbook


def test_ac4_grouping_and_repeat_intervals():
    routing = load_routing()
    assert routing.get("grouping", {}).get("group_interval") == "5m", "同类告警应 5 分钟合并一次"
    critical_route = next(r for r in routing["routes"] if r["match"]["severity"] == "critical")
    assert critical_route.get("repeat_interval") == "15m", "critical 应每 15 分钟重复提醒"
