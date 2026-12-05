# -*- coding: utf-8 -*-
"""Pytest 统一入口：子进程运行两套自写测试，保持其独立运行能力。"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run_script(script: str) -> None:
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "src" / script)],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    assert proc.returncode == 0, (
        f"{script} 退出码 {proc.returncode}\n{output[-6000:]}"
    )
    assert "RESULT:" in output, f"{script} 未输出 RESULT\n{output[-6000:]}"
    assert "0 failed" in output, f"{script} 存在失败项\n{output[-6000:]}"
    assert "FAIL:" not in output, f"{script} 输出包含 FAIL:\n{output[-6000:]}"


def test_smoke_test_all_checks():
    _run_script("smoke_test.py")


def test_regression_test_all_checks():
    _run_script("regression_test.py")
