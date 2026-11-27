"""变异自证：证明测试真的能抓住交付物错误，不是摆设。

用法（在仓根目录）：python3 scripts/mutation_check.py [pytest 解释器，默认 sys.executable]
三相：
  A 相：原仓 pytest 全过；
  B 相：复制一份到临时目录，把 disk_usage_critical 的阈值从 0.95 改成 0.50，
        AC1 阈值测试必须变红，且变红的正是 test_ac1_mandated_thresholds；
  C 相：原仓 pytest 再跑全过，且 rules/alert-rules.yaml 的 SHA256 与变异前一致。
任一相不符即 exit 1。原仓文件全程只读，不被修改。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET_TEST = "test_ac1_mandated_thresholds"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_pytest(py: str, cwd: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(cwd / "src") + os.pathsep + str(cwd / "tests")
    cmd = [py, "-m", "pytest", "-q"] + (extra or [])
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=600)


def main() -> int:
    # 只取绝对路径，不解引用符号链接（.venv/bin/python 是到系统解释器的软链，
    # Path.resolve() 会把它解成 /usr/bin/python3.12，那里没有 pytest）。
    py = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else sys.executable
    rules_file = ROOT / "rules" / "alert-rules.yaml"
    before = sha256(rules_file)

    print("=== A 相：原仓 pytest ===")
    a = run_pytest(py, ROOT)
    print(a.stdout.strip().splitlines()[-1] if a.stdout.strip() else a.stderr.strip())
    if a.returncode != 0:
        print("MUTATION CHECK: FAIL（A 相原仓测试未通过）")
        return 1

    print("=== B 相：磁盘 critical 阈值 0.95 改 0.50，AC1 阈值测试必须变红 ===")
    # 临时目录必须放在仓外：setup.sh 把 TMPDIR 指到仓内 .tmp-pip，
    # 默认 TemporaryDirectory 会落进仓内，copytree 再把临时目录本身拷进去造成无限递归。
    tmpbase = Path.home() / ".tmp"
    tmpbase.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="alerting-mutation-", dir=tmpbase) as tmp:
        tmp_path = Path(tmp) / "repo"
        shutil.copytree(
            ROOT, tmp_path,
            ignore=shutil.ignore_patterns(".git", ".venv", ".tmp-pip", "__pycache__", ".pytest_cache", "evidence", ".test-disk"),
        )
        mutated = tmp_path / "rules" / "alert-rules.yaml"
        text = mutated.read_text(encoding="utf-8")
        assert ") > 0.95" in text, "变异目标阈值 0.95 未找到"
        mutated.write_text(text.replace(") > 0.95", ") > 0.50", 1), encoding="utf-8")
        b = run_pytest(py, tmp_path, ["tests/test_ac1_rules.py"])
        tail = (b.stdout + b.stderr).strip().splitlines()
        print("\n".join(tail[-5:]))
        if b.returncode == 0:
            print("MUTATION CHECK: FAIL（B 相变异后测试仍全过，测试抓不住错误）")
            return 1
        if TARGET_TEST not in (b.stdout + b.stderr):
            print("MUTATION CHECK: FAIL（B 相变红的不是目标断言 %s）" % TARGET_TEST)
            return 1
        print("B 相变红的正是目标断言 %s" % TARGET_TEST)

    print("=== C 相：原仓 pytest 再跑 + 规则文件未被改动 ===")
    c = run_pytest(py, ROOT)
    print(c.stdout.strip().splitlines()[-1] if c.stdout.strip() else c.stderr.strip())
    if c.returncode != 0:
        print("MUTATION CHECK: FAIL（C 相原仓测试未通过）")
        return 1
    if sha256(rules_file) != before:
        print("MUTATION CHECK: FAIL（原仓 alert-rules.yaml 被改动）")
        return 1
    print("MUTATION CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
