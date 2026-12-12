"""Read-only Windows process guards shared by NCR and the offline provider."""

import os

BLOCKING = {"cyberpunk2077.exe", "redlauncher.exe", "redprelauncher.exe",
            "redmod.exe", "steam.exe", "vortex.exe"}


def guard_processes(blocking_names=None):
    blocking_names = BLOCKING if blocking_names is None else blocking_names
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
            ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
            ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
            ("exe", wintypes.WCHAR * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    snapshot = kernel.CreateToolhelp32Snapshot
    snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    snapshot.restype = wintypes.HANDLE
    first, following = kernel.Process32FirstW, kernel.Process32NextW
    for read in (first, following):
        read.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
        read.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    handle = snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    entry = ProcessEntry()
    entry.size = ctypes.sizeof(entry)
    blocking = set()
    try:
        if not first(handle, ctypes.byref(entry)):
            raise ctypes.WinError(ctypes.get_last_error())
        while True:
            if entry.exe.casefold() in blocking_names:
                blocking.add(entry.exe)
            if not following(handle, ctypes.byref(entry)):
                error = ctypes.get_last_error()
                if error != 18:  # ERROR_NO_MORE_FILES
                    raise ctypes.WinError(error)
                break
    finally:
        close(handle)
    if blocking:
        raise ValueError("Close these processes before continuing: " + ", ".join(sorted(blocking)))
