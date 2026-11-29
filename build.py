#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка Snowfall в исполняемый файл через PyInstaller.

Windows -> dist/Snowfall.exe (один файл)
macOS   -> dist/Snowfall.app (бандл приложения)
Linux   -> dist/Snowfall (один файл)
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent


def main() -> None:
    if sys.platform == "win32":
        icon = ROOT / "assets" / "icon.ico"
    elif sys.platform == "darwin":
        icon = ROOT / "assets" / "icon.icns"
    else:
        icon = ROOT / "assets" / "icon.png"

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--name", "Snowfall",
        "--windowed",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    if icon.exists():
        cmd += ["--icon", str(icon)]
    if sys.platform in ("win32", "linux"):
        cmd += ["--onefile"]
    cmd += [str(ROOT / "snowfall.py")]

    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    print("Build complete:", ROOT / "dist")


if __name__ == "__main__":
    main()
