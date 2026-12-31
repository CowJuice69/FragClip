"""Launch a process on a separate Windows desktop ("headless" rendering).

CS2 + HLAE need a real GPU window, but the window does not have to appear on
the interactive desktop.  This helper creates a new desktop in the current
window station (WinSta0) and starts the target process there with
``STARTUPINFOW.lpDesktop``.  Child processes (HLAE's custom loader starts
cs2.exe) inherit the desktop, so the game runs unwatched while the user keeps
using their desktop.

Usage (internal):  python -m fragclip.services.win_desktop <spec.json>
spec = {"cmd": [...], "cwd": "...", "desktop": "FragClipRender", "log": "...", "env": {...}}

Runs as a tiny launcher process; exits with the child's exit code.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
from pathlib import Path

GENERIC_ALL = 0x10000000
STARTF_USESTDHANDLES = 0x00000100
INFINITE = 0xFFFFFFFF

if os.name == "nt":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD),
            ("lpReserved", wt.LPWSTR),
            ("lpDesktop", wt.LPWSTR),
            ("lpTitle", wt.LPWSTR),
            ("dwX", wt.DWORD),
            ("dwY", wt.DWORD),
            ("dwXSize", wt.DWORD),
            ("dwYSize", wt.DWORD),
            ("dwXCountChars", wt.DWORD),
            ("dwYCountChars", wt.DWORD),
            ("dwFillAttribute", wt.DWORD),
            ("dwFlags", wt.DWORD),
            ("wShowWindow", wt.WORD),
            ("cbReserved2", wt.WORD),
            ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
            ("hStdInput", wt.HANDLE),
            ("hStdOutput", wt.HANDLE),
            ("hStdError", wt.HANDLE),
        ]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", wt.HANDLE),
            ("hThread", wt.HANDLE),
            ("dwProcessId", wt.DWORD),
            ("dwThreadId", wt.DWORD),
        ]

    _user32.CreateDesktopW.restype = wt.HANDLE
    _user32.CreateDesktopW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
    _user32.CloseDesktop.argtypes = [wt.HANDLE]
    _user32.CloseDesktop.restype = wt.BOOL
    _kernel32.CreateProcessW.restype = wt.BOOL
    _kernel32.CreateProcessW.argtypes = [
        wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD,
        ctypes.c_void_p, wt.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p,
    ]
    _kernel32.WaitForSingleObject.restype = wt.DWORD
    _kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    _kernel32.GetExitCodeProcess.restype = wt.BOOL
    _kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]
    _kernel32.SetHandleInformation.restype = wt.BOOL
    _kernel32.SetHandleInformation.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD]


def _launch_hidden(spec: dict) -> int:
    for key, value in (spec.get("env") or {}).items():
        os.environ[str(key)] = str(value)

    cmd: list[str] = [str(a) for a in spec["cmd"]]
    cwd = spec.get("cwd") or None
    command_line = subprocess.list2cmdline(cmd)
    desktop_name = str(spec.get("desktop") or "FragClipRender")
    log_path = spec.get("log")

    log_fh = open(log_path, "wb") if log_path else None
    hlog = None
    if log_fh is not None:
        import msvcrt

        hlog = msvcrt.get_osfhandle(log_fh.fileno())
        _kernel32.SetHandleInformation(wt.HANDLE(hlog), 1, 1)  # HANDLE_FLAG_INHERIT

    hdesk = None
    if os.name == "nt":
        try:
            hdesk = _user32.CreateDesktopW(desktop_name, None, None, 0, GENERIC_ALL, None)
        except Exception:  # noqa: BLE001
            hdesk = None

    def write_log(text: str) -> None:
        if log_fh is not None:
            try:
                log_fh.write((text + "\n").encode("utf-8", "replace"))
                log_fh.flush()
            except OSError:
                pass

    proc_handle = None
    try:
        if os.name == "nt":
            si = STARTUPINFOW()
            si.cb = ctypes.sizeof(STARTUPINFOW)
            if hdesk:
                si.dwFlags = STARTF_USESTDHANDLES
                si.hStdInput = wt.HANDLE(hlog) if hlog is not None else None
                si.hStdOutput = wt.HANDLE(hlog) if hlog is not None else None
                si.hStdError = wt.HANDLE(hlog) if hlog is not None else None
                si.lpDesktop = desktop_name
            pi = PROCESS_INFORMATION()
            buf = ctypes.create_unicode_buffer(command_line)
            ok = _kernel32.CreateProcessW(
                None, buf, None, None, True, 0, None, cwd, ctypes.byref(si), ctypes.byref(pi),
            )
            if ok:
                proc_handle = pi.hProcess
                _kernel32.WaitForSingleObject(pi.hProcess, INFINITE)
                code = wt.DWORD(0)
                _kernel32.GetExitCodeProcess(pi.hProcess, ctypes.byref(code))
                _kernel32.CloseHandle(pi.hThread)
                _kernel32.CloseHandle(pi.hProcess)
                proc_handle = None
                return int(code.value)
            write_log(f"[launcher] CreateProcessW failed (error {ctypes.get_last_error()}); using the normal desktop.")
        # fallback: normal desktop
        result = subprocess.run(cmd, cwd=cwd)
        return int(result.returncode)
    finally:
        if proc_handle:
            try:
                _kernel32.CloseHandle(proc_handle)
            except Exception:  # noqa: BLE001
                pass
        if hdesk:
            try:
                _user32.CloseDesktop(hdesk)
            except Exception:  # noqa: BLE001
                pass
        if log_fh is not None:
            log_fh.close()


def main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    if not argv:
        print("usage: python -m fragclip.services.win_desktop <spec.json>", file=sys.stderr)
        return 2
    spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    return _launch_hidden(spec)


if __name__ == "__main__":
    sys.exit(main())
