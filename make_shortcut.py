#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 Windows COM (IShellLink + IPersistFile) 创建桌面快捷方式。

不依赖 pywin32，直接 ctypes 调 vtable。
"""
import ctypes
import os
import sys
import uuid
from ctypes import POINTER, byref, c_int, c_long, c_void_p, c_wchar_p

BASE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "wscript.exe")
ARGS = '"%s"' % os.path.join(BASE, "launch.vbs")
WORKDIR = BASE
ICON = os.path.join(BASE, "app.ico")
DESC = "PromptForge - 一句话变专属提示词"

CLSID_SHELLLINK = "00021401-0000-0000-C000-000000000046"
IID_ISHELLLINKW = "000214F9-0000-0000-C000-000000000046"
IID_IPERSISTFILE = "0000010B-0000-0000-C000-000000000046"

# IShellLinkW vtable 下标（IUnknown 占 0-2）
IIDX_QUERY_INTERFACE = 0
IIDX_RELEASE = 2
IIDX_SET_DESCRIPTION = 7
IIDX_SET_WORKDIR = 9
IIDX_SET_ARGUMENTS = 11
IIDX_SET_ICON = 17
IIDX_SET_PATH = 20
# IPersistFile
PIDX_SAVE = 6


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, s):
        u = uuid.UUID(s)
        super().__init__(u.time_low, u.time_mid, u.time_hi_version,
                         (ctypes.c_ubyte * 8)(*u.bytes[8:]))


def _vcall(ptr, index, argtypes, *args):
    vtbl = ctypes.cast(ptr, POINTER(POINTER(c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(c_long, c_void_p, *argtypes)
    return proto(vtbl[index])(ptr, *args)


def desktop_dir():
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as k:
            v, _ = winreg.QueryValueEx(k, "Desktop")
        v = os.path.expandvars(v)
        if os.path.isdir(v):
            return v
    except Exception:
        pass
    for c in (os.path.expanduser("~/Desktop"), os.path.expanduser("~/OneDrive/Desktop"),
              os.path.expanduser("~/桌面")):
        if os.path.isdir(c):
            return c
    raise SystemExit("找不到桌面目录")


def main():
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx(None, 0x2)  # APARTMENTTHREADED

    clsid = GUID(CLSID_SHELLLINK)
    iid = GUID(IID_ISHELLLINKW)
    ptr = c_void_p()
    hr = ole32.CoCreateInstance(byref(clsid), None, 1, byref(iid), byref(ptr))
    if hr != 0 or not ptr:
        raise SystemExit("CoCreateInstance 失败: 0x%08X" % (hr & 0xFFFFFFFF))

    try:
        _vcall(ptr, IIDX_SET_PATH, [c_wchar_p], TARGET)
        _vcall(ptr, IIDX_SET_ARGUMENTS, [c_wchar_p], ARGS)
        _vcall(ptr, IIDX_SET_WORKDIR, [c_wchar_p], WORKDIR)
        _vcall(ptr, IIDX_SET_DESCRIPTION, [c_wchar_p], DESC)
        _vcall(ptr, IIDX_SET_ICON, [c_wchar_p, c_int], ICON, 0)

        pidl = GUID(IID_IPERSISTFILE)
        persist = c_void_p()
        _vcall(ptr, IIDX_QUERY_INTERFACE, [POINTER(GUID), POINTER(c_void_p)],
               byref(pidl), byref(persist))

        out = os.path.join(desktop_dir(), "PromptForge.lnk")
        if os.path.exists(out):
            os.remove(out)
        hr = _vcall(persist, PIDX_SAVE, [c_wchar_p, c_int], out, 1)
        _vcall(persist, IIDX_RELEASE, [])
        if hr != 0:
            raise SystemExit("Save 失败: 0x%08X" % (hr & 0xFFFFFFFF))
        print("已创建:", out, os.path.getsize(out), "bytes")
    finally:
        _vcall(ptr, IIDX_RELEASE, [])
        ole32.CoUninitialize()


if __name__ == "__main__":
    main()
