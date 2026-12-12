"""Add the Night City Restore launcher folder to the Windows user PATH."""

import argparse
import ntpath
import os
import sys
from pathlib import Path


def add_user_path(folder):
    import winreg

    entry = str(folder)
    if ";" in entry:
        raise ValueError("Move the launcher to a folder without a semicolon in its path.")

    access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, access) as key:
        try:
            current, value_type = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            current, value_type = "", winreg.REG_SZ
        if value_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            raise ValueError("The user Path registry value is not a string.")

        effective = current
        if value_type == winreg.REG_EXPAND_SZ:
            effective = winreg.ExpandEnvironmentStrings(current)
            if winreg.ExpandEnvironmentStrings(entry) != entry:
                raise ValueError("The launcher path would be changed by environment variable expansion.")

        wanted = ntpath.normcase(ntpath.normpath(entry))
        existing = {
            ntpath.normcase(ntpath.normpath(part.strip().strip('"')))
            for part in effective.split(";") if part.strip()
        }
        if wanted in existing:
            return False

        separator = ";" if current and not current.endswith(";") else ""
        winreg.SetValueEx(key, "Path", 0, value_type, current + separator + entry)
        return True


def notify_windows():
    import ctypes
    from ctypes import wintypes

    # WM_SETTINGCHANGE tells Explorer to refresh the environment for new processes.
    send = ctypes.WinDLL("user32").SendMessageTimeoutW
    send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR,
                     wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    send.restype = wintypes.LPARAM
    send(0xFFFF, 0x001A, 0, "Environment", 0x0002, 1000, None)


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        if os.name != "nt":
            raise ValueError("PATH setup requires Windows.")
        folder = Path(__file__).resolve().parents[3]
        if not (folder / "ncr.cmd").is_file():
            raise ValueError(f"ncr.cmd is missing from {folder}")
        if add_user_path(folder):
            notify_windows()
            print(f"Added to your Windows user PATH: {folder}")
        else:
            print(f"Already in your Windows user PATH: {folder}")
        print("Open a new PowerShell window and run ncr --help.")
        return 0
    except (OSError, ValueError) as error:
        print(f"ncr_setup.py: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
