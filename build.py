# -*- coding: utf-8 -*-
"""DriveIcon Studio 自动化发布：版本校验 -> 测试门禁 -> PyInstaller -> 产物验收。"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterable, List, Tuple

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
EXE = ROOT / "DriveIconStudio.exe"
BUILD_DIR = ROOT / "build"
DIST_DIR = ROOT / "dist"
SPEC_FILE = ROOT / "DriveIconStudio.spec"

REQUIRED_RESOURCES = (
    SRC / "main.py",
    SRC / "app.ico",
    SRC / "check.png",
    SRC / "version_info.txt",
)


class BuildError(RuntimeError):
    pass


def _fail(message: str) -> None:
    print(f"ERROR: {message}", flush=True)
    raise SystemExit(1)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def read_and_check_versions() -> str:
    constants = _read_text(SRC / "driveicon" / "constants.py")
    match = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', constants)
    if not match:
        raise BuildError("constants.py 中找不到 __version__")
    version = match.group(1)
    target = tuple(int(x) for x in version.split("."))
    if len(target) != 3:
        raise BuildError(f"无法解析版本号：{version}")

    info = _read_text(SRC / "version_info.txt")
    for key in ("filevers", "prodvers"):
        m = re.search(rf"{key}\s*=\s*\(([^)]+)\)", info)
        if not m:
            raise BuildError(f"version_info.txt 缺少 {key}")
        nums = tuple(int(x.strip()) for x in m.group(1).split(",") if x.strip())
        if nums[:3] != target:
            raise BuildError(
                f"version_info.txt {key}={nums} 与 constants.py {version} 不一致"
            )

    for key in ("FileVersion", "ProductVersion"):
        m = re.search(
            rf"StringStruct\(\s*['\"]{key}['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)",
            info,
        )
        if not m:
            raise BuildError(f"version_info.txt 缺少 {key} 字符串")
        if m.group(1).strip() != version:
            raise BuildError(
                f"version_info.txt {key}={m.group(1)} 与 constants.py {version} 不一致"
            )
    return version


def check_resources() -> None:
    missing = [str(p.relative_to(ROOT)) for p in REQUIRED_RESOURCES if not p.exists()]
    if missing:
        raise BuildError("缺少必要资源：" + "、".join(missing))


def _test_env() -> dict:
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _run_capture(cmd: List[str], *, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(ROOT),
        env=_test_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _print_tail(proc: subprocess.CompletedProcess, lines: int = 35) -> None:
    text = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if not text:
        return
    for line in text.splitlines()[-lines:]:
        print("  " + line, flush=True)


def _run_checked(name: str, cmd: List[str], timeout: int = 300) -> str:
    print(f"[测试] {name}", flush=True)
    proc = _run_capture(cmd, timeout=timeout)
    if proc.returncode != 0:
        print(f"[失败] {name} 退出码 {proc.returncode}", flush=True)
        _print_tail(proc, 60)
        raise BuildError(f"测试门禁失败：{name}")
    output = (proc.stdout or "") + (proc.stderr or "")
    if "FAIL:" in output or "failed" in output and "0 failed" not in output:
        print(f"[失败] {name} 输出包含失败标记", flush=True)
        _print_tail(proc, 60)
        raise BuildError(f"测试门禁失败：{name}")
    result_lines = [line.strip() for line in output.splitlines() if "RESULT:" in line]
    if result_lines:
        print("  " + result_lines[-1], flush=True)
    else:
        print("  " + output.strip().splitlines()[-1] if output.strip() else "  OK", flush=True)
    return output


def run_test_gate() -> None:
    pytest_probe = _run_capture([sys.executable, "-m", "pytest", "--version"], timeout=30)
    if pytest_probe.returncode != 0:
        _print_tail(pytest_probe, 20)
        raise BuildError("pytest 不可用；请先安装 pytest")
    _run_checked("smoke_test.py", [sys.executable, str(SRC / "smoke_test.py")])
    _run_checked("regression_test.py", [sys.executable, str(SRC / "regression_test.py")])
    _run_checked("pytest", [sys.executable, "-m", "pytest", "-q"])


def _clean_workspace_caches() -> None:
    for path in (
        ROOT / ".pytest_cache",
        ROOT / "__pycache__",
        ROOT / "tests" / "__pycache__",
    ):
        shutil.rmtree(path, ignore_errors=True)
    for path in SRC.rglob("__pycache__"):
        shutil.rmtree(path, ignore_errors=True)


def _clean_build_artifacts(include_workdir: bool = False) -> None:
    if include_workdir:
        shutil.rmtree(BUILD_DIR, ignore_errors=True)
        shutil.rmtree(DIST_DIR, ignore_errors=True)
    if SPEC_FILE.exists():
        try:
            SPEC_FILE.unlink()
        except OSError:
            pass
    _clean_workspace_caches()


def build_exe() -> Path:
    _clean_build_artifacts(include_workdir=True)
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name", "DriveIconStudio",
        "--icon", str(SRC / "app.ico"),
        "--uac-admin",
        "--version-file", str(SRC / "version_info.txt"),
        "--paths", str(SRC),
        "--workpath", str(BUILD_DIR),
        "--distpath", str(DIST_DIR),
        "--add-data", f"{SRC / 'app.ico'};.",
        "--add-data", f"{SRC / 'check.png'};.",
        "--exclude-module", "tkinter",
        "--exclude-module", "PyQt5",
        "--exclude-module", "PyQt6",
        str(SRC / "main.py"),
    ]
    print("[打包] " + " ".join(str(x) for x in cmd), flush=True)
    proc = _run_capture(cmd, timeout=600)
    if proc.returncode != 0:
        print(f"[失败] PyInstaller 退出码 {proc.returncode}", flush=True)
        _print_tail(proc, 80)
        raise BuildError("PyInstaller 打包失败")
    built = DIST_DIR / "DriveIconStudio.exe"
    if not built.exists() or built.stat().st_size <= 0:
        raise BuildError("PyInstaller 未生成有效 DriveIconStudio.exe")
    shutil.copy2(built, EXE)
    _clean_build_artifacts(include_workdir=True)
    if not EXE.exists() or EXE.stat().st_size <= 0:
        raise BuildError("复制最终 EXE 失败")
    return EXE


def read_exe_version() -> str:
    command = (
        "$v=(Get-Item -LiteralPath '"
        + str(EXE).replace("'", "''")
        + "').VersionInfo; Write-Output ($v.FileVersion + '|' + $v.ProductVersion)"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
    )
    if proc.returncode != 0:
        raise BuildError("读取 EXE 版本资源失败：" + (proc.stderr or ""))
    line = (proc.stdout or "").strip()
    parts = [x.strip() for x in line.split("|")]
    if len(parts) != 2:
        raise BuildError(f"无法解析 EXE 版本资源：{line!r}")
    return parts[0]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="构建 DriveIcon Studio 发布版")
    parser.add_argument(
        "--skip-tests", action="store_true",
        help="跳过 smoke/regression/pytest 测试门禁（仅供已单独验证过的发布）",
    )
    args = parser.parse_args(argv)
    try:
        version = read_and_check_versions()
        check_resources()
        print(f"[版本] constants.py / version_info.txt = {version}", flush=True)
        print("[资源] main.py / app.ico / check.png / version_info.txt 完整", flush=True)
        if not args.skip_tests:
            run_test_gate()
        else:
            print("[测试] 已按 --skip-tests 跳过", flush=True)
        build_exe()
        exe_version = read_exe_version()
        if not exe_version.startswith(version):
            raise BuildError(
                f"EXE VersionInfo={exe_version} 与预期 {version} 不一致"
            )
        size = EXE.stat().st_size
        digest = sha256(EXE)
        print("[完成] 构建成功", flush=True)
        print(f"  版本: {version}", flush=True)
        print(f"  文件: {EXE}", flush=True)
        print(f"  大小: {size} 字节 ({size / 1024 / 1024:.2f} MiB)", flush=True)
        print(f"  SHA-256: {digest}", flush=True)
        print(f"  EXE VersionInfo: {exe_version}", flush=True)
        return 0
    except (BuildError, subprocess.TimeoutExpired) as exc:
        _fail(str(exc))
    return 1


if __name__ == "__main__":
    sys.exit(main())
