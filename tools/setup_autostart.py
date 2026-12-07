"""在 Windows 启动目录/桌面创建「原神助手」快捷方式（也可删除）。"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "原神助手.lnk"


def pythonw() -> Path:
    venv = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if venv.is_file():
        return venv
    candidate = Path(sys.executable).with_name("pythonw.exe")
    return candidate if candidate.is_file() else Path(sys.executable)


def startup_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise SystemExit("找不到 APPDATA")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def desktop_dir() -> Path:
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "[Environment]::GetFolderPath('Desktop')",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    path = (result.stdout or "").strip()
    return Path(path) if path else Path(os.environ.get("USERPROFILE", str(ROOT))) / "Desktop"


def ps(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def create(link: Path) -> None:
    target = pythonw()
    arguments = "-m app --port 8787 --no-browser"
    script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut({ps(str(link))}); "
        f"$s.TargetPath = {ps(str(target))}; "
        f"$s.Arguments = {ps(arguments)}; "
        f"$s.WorkingDirectory = {ps(str(ROOT))}; "
        "$s.WindowStyle = 7; "
        "$s.Description = '原神助手本地服务'; "
        "$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    print(("已创建" if link.is_file() else "创建失败") + "：" + str(link))


def main() -> None:
    parser = argparse.ArgumentParser(description="设置/取消原神助手开机自启")
    parser.add_argument("--remove", action="store_true", help="删除自启快捷方式")
    parser.add_argument("--desktop", action="store_true", help="同时在桌面创建快捷方式")
    args = parser.parse_args()
    link = startup_dir() / NAME
    if args.remove:
        for path in (link, desktop_dir() / NAME):
            if path.is_file():
                path.unlink()
                print("已删除：" + str(path))
            else:
                print("不存在：" + str(path))
        return
    create(startup_dir() / NAME)
    if args.desktop:
        create(desktop_dir() / NAME)
    print("下次登录 Windows 会自动在后台启动，浏览器打开 http://127.0.0.1:8787/")


if __name__ == "__main__":
    main()
