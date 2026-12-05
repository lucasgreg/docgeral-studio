# -*- coding: utf-8 -*-
"""processos.py - stopping a video's whole process tree, straight through Windows (no taskkill).

Measured 27/set with the PC at 100 %: `taskkill /PID <run> /T /F` hung for minutes and the Excluir of 6 videos stood
still behind it. Here the tree comes from one snapshot of the processes (instant) and each one is ended with
TerminateProcess, children first. A child only counts if it was born AFTER its parent (a PID the system reused for an
unrelated process is never touched).

    arvore(pid)            -> [pid, children, grandchildren...]
    encerra(pid, espera=10) -> True when the whole tree is gone
"""
import ctypes
import os
import time
from ctypes import wintypes

_TH32CS_SNAPPROCESS = 0x2
_TERMINAR, _CONSULTAR, _SINCRONIZAR = 0x0001, 0x1000, 0x00100000


class _PE(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def _nascimento(pid):
    """Creation time of a live process (FILETIME as int), or None."""
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(_CONSULTAR, False, int(pid))
    if not h:
        return None
    try:
        c, e, k, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
            return None
        return (c.dwHighDateTime << 32) | c.dwLowDateTime
    finally:
        k32.CloseHandle(h)


def arvore(pid):
    if os.name != "nt":
        return [int(pid)]
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    filhos = {}
    try:
        e = _PE()
        e.dwSize = ctypes.sizeof(_PE)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.th32ProcessID != e.th32ParentProcessID:
                filhos.setdefault(e.th32ParentProcessID, []).append(e.th32ProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    out, fila = [], [int(pid)]
    while fila:
        p = fila.pop()
        if p in out:
            continue
        out.append(p)
        nasc_pai = _nascimento(p)
        for c in filhos.get(p, []):
            nc = _nascimento(c)
            if nasc_pai is not None and nc is not None and nc >= nasc_pai:     # born after the parent: really its child
                fila.append(c)
    return out


def encerra(pid, espera=10.0):
    """Ends the process and every descendant (children first). True when none is left alive."""
    if os.name != "nt":
        try:
            os.kill(int(pid), 9)
        except OSError:
            pass
        return True
    k32 = ctypes.windll.kernel32
    todos = arvore(pid)
    for p in reversed(todos):
        h = k32.OpenProcess(_TERMINAR | _SINCRONIZAR, False, p)
        if h:
            k32.TerminateProcess(h, 1)
            k32.CloseHandle(h)
    fim = time.time() + espera
    while time.time() < fim:
        vivos = [p for p in todos if _nascimento(p) is not None and _vivo(p)]
        if not vivos:
            return True
        time.sleep(0.25)
    return False


def _vivo(pid):
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(_CONSULTAR, False, int(pid))
    if not h:
        return False
    try:
        cod = wintypes.DWORD()
        return bool(k32.GetExitCodeProcess(h, ctypes.byref(cod))) and cod.value == 259
    finally:
        k32.CloseHandle(h)
