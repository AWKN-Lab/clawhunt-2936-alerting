"""pytest 共享夹具：规则与路由只读加载。"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def load_rules() -> list[dict]:
    data = yaml.safe_load((ROOT / "rules" / "alert-rules.yaml").read_text(encoding="utf-8"))
    rules: list[dict] = []
    for group in data.get("groups", []):
        rules.extend(group.get("rules", []))
    return rules


def load_routing() -> dict:
    return yaml.safe_load((ROOT / "config" / "notification-routing.yaml").read_text(encoding="utf-8"))
