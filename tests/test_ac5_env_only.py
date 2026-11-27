"""AC5：通知地址与凭据全部从环境变量读取，配置文件中没有明文 webhook。"""

import re

from conftest import ROOT, load_routing


def _walk_strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _walk_strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_strings(item)


def test_ac5_no_plaintext_webhook_in_config():
    # 只查解析后的值，不查注释：注释里写 http:// 是说明文字，不是地址。
    for value in _walk_strings(load_routing()):
        assert "http://" not in value, "路由配置含明文 http 地址"
        assert "https://" not in value, "路由配置含明文 https 地址"


def test_ac5_all_receivers_use_env_placeholders():
    routing = load_routing()
    for receiver in routing.get("receivers", []):
        for key, value in receiver.items():
            if key in ("name", "phone_call_target_role"):
                continue
            assert isinstance(value, str) and re.fullmatch(r"\$\{[A-Z_][A-Z0-9_]*\}", value), (
                f"{receiver.get('name')}.{key} 不是环境变量占位符：{value!r}"
            )


def test_ac5_env_vars_listed_in_example():
    text = (ROOT / "config" / "notification-routing.yaml").read_text(encoding="utf-8")
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    listed = set(re.findall(r"^([A-Z_][A-Z0-9_]*)=$", example, flags=re.M))
    for var in re.findall(r"\$\{([A-Z_][A-Z0-9_]*)\}", text):
        assert var in listed, f"环境变量 {var} 未在 .env.example 列出"


def test_ac5_routing_by_severity():
    routing = load_routing()
    by_severity = {r["match"]["severity"]: r["receiver"] for r in routing["routes"]}
    assert by_severity["critical"] == "duty-group-and-phone", "critical 应发值班群并电话呼叫"
    assert by_severity["warning"] == "duty-group-only", "warning 应只发值班群"
    assert by_severity["info"] == "daily-digest", "info 应汇入日报"
