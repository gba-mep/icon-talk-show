# -*- coding: utf-8 -*-
"""
檔案群 · 把一個資料夾入面每個圖示變成一個人
--------------------------------------------------
・啟動後，資料夾內每個文件／捷徑／子資料夾都會變成一個「人」
・佢哋會自己喺桌面彈出聊天框，你一言我一語，無限輪迴傾落去
・按 ESC 或 Alt+F4 先會結束（拖去邊個視窗都有效）

用法：
    pythonw 檔案群.py "D:\\你的資料夾"
    或者直接雙擊 啟動.bat，開頭會問你揀邊個資料夾
"""

import os
import sys
import json
import math
import random
import time
import ctypes
import ctypes.wintypes as wt
import threading
import traceback
import queue
import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageDraw, ImageFont, ImageTk, ImageOps, ImageColor

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)     # 打包成 exe 之後，設定檔放喺 exe 隔籬
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "設定.json")
LOG_PATH = os.path.join(APP_DIR, "錯誤.log")
CUSTOM_PATH = os.path.join(APP_DIR, "我的語料.txt")


def load_custom(path):
    """自訂語料：一行一句，# 開頭是註釋；回 (句列表, mtime)"""
    try:
        mt = os.path.getmtime(path)
        with open(path, "r", encoding="utf-8-sig") as f:
            lines = [ln.strip() for ln in f
                     if ln.strip() and not ln.strip().startswith("#")]
        return lines[:500], mt
    except Exception:
        return [], 0

# 語言：mix = 粵語＋普通話混合；hk = 全部粵語；cn = 全部普通話
FORCE_LANG = "mix"


def lang_list():
    return [("mix", "混合"), ("hk", "粵語"), ("cn", "普通話")]



def log_error(msg):
    """寫錯誤日誌；超過 1MB 就輪替，唔會無限長大"""
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1000000:
            try:
                os.replace(LOG_PATH, LOG_PATH + ".1")
            except Exception:
                pass
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass

KEY = "#010203"          # 透明色鍵（唔會同介面顏色撞）
KEYRGB = (1, 2, 3)


class _BMIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class _BMI(ctypes.Structure):
    _fields_ = [("bmiHeader", _BMIH), ("bmiColors", wt.DWORD * 3)]


class _BLENDFN(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
                ("SourceConstantAlpha", ctypes.c_byte), ("AlphaFormat", ctypes.c_byte)]


def root_hwnd(hwnd):
    try:
        u = ctypes.windll.user32
        u.GetAncestor.argtypes = [wt.HWND, wt.UINT]
        u.GetAncestor.restype = wt.HWND
        p = u.GetAncestor(hwnd, 2)
        return p or hwnd
    except Exception:
        return hwnd


def ulw_paint(hwnd, img, alpha=1.0, x=None, y=None):
    """逐像素透明上圖：氣泡邊緣平滑、無色鍵雜邊，alpha 亦可調（做淡入淡出）"""
    try:
        u = ctypes.windll.user32
        g = ctypes.windll.gdi32
        u.GetDC.argtypes = [wt.HWND]
        u.GetDC.restype = wt.HDC
        u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
        u.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.c_void_p, ctypes.c_void_p,
                                          wt.HDC, ctypes.c_void_p, wt.DWORD,
                                          ctypes.c_void_p, wt.DWORD]
        u.UpdateLayeredWindow.restype = wt.BOOL
        g.CreateCompatibleDC.argtypes = [wt.HDC]
        g.CreateCompatibleDC.restype = wt.HDC
        g.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.c_void_p,
                                       wt.HANDLE, wt.DWORD]
        g.CreateDIBSection.restype = wt.HBITMAP
        g.SelectObject.argtypes = [wt.HDC, wt.HANDLE]
        g.SelectObject.restype = wt.HANDLE
        g.DeleteObject.argtypes = [wt.HANDLE]
        g.DeleteDC.argtypes = [wt.HDC]

        hwnd = root_hwnd(hwnd)
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if not ex & WS_EX_LAYERED:
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED)

        if img.mode != "RGBA":
            img = img.convert("RGBA")
        w, h = img.size
        data = img.tobytes("raw", "BGRA")

        hdc_screen = u.GetDC(0)
        hdc = g.CreateCompatibleDC(hdc_screen)
        bmi = _BMI()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BMIH)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bits = ctypes.c_void_p()
        hbmp = g.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        g.SelectObject(hdc, hbmp)
        ctypes.memmove(bits, data, len(data))

        a = int(max(0, min(255, round(alpha * 255))))
        blend = _BLENDFN(0, 0, a, 1)          # AC_SRC_ALPHA
        size = wt.SIZE(w, h)
        src = wt.POINT(0, 0)
        if x is None:
            pt_dst = None
        else:
            pt_dst = wt.POINT(int(x), int(y))
        ok = u.UpdateLayeredWindow(hwnd, hdc_screen,
                                   ctypes.byref(pt_dst) if pt_dst else None,
                                   ctypes.byref(size), hdc, ctypes.byref(src), 0,
                                   ctypes.byref(blend), 2)
        g.DeleteObject(hbmp)
        g.DeleteDC(hdc)
        u.ReleaseDC(0, hdc_screen)
        return bool(ok)
    except Exception:
        log_error(traceback.format_exc())
        return False


# ---------------------------------------------------------------- DPI
def enable_dpi():
    """一定要喺 Tk 建窗之前叫；三種寫法逐個試，唔理回傳值，之後用實際 DPI 校正"""
    for fn in (lambda: ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_int(-4)),
               lambda: ctypes.windll.shcore.SetProcessDpiAwareness(2),
               lambda: ctypes.windll.user32.SetProcessDPIAware()):
        try:
            fn()
        except Exception:
            pass


enable_dpi()


def system_dpi():
    u = ctypes.windll.user32
    for target in ("desktop", "system"):
        try:
            if target == "desktop":
                d = u.GetDpiForWindow(u.GetDesktopWindow())
            else:
                d = u.GetDpiForSystem()
            if d and d >= 96:
                return d
        except Exception:
            continue
    return 96


SCALE = max(1.0, system_dpi() / 96.0)
S = lambda v: int(round(v * SCALE))          # 像素縮放


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def short_path(p):
    p = (p or "").replace("\\", "/").rstrip("/")
    if not p:
        return "未選"
    parts = [x for x in p.split("/") if x]
    if len(parts) > 3:
        return "…/" + "/".join(parts[-3:])
    return p


# ---------------------------------------------------------------- 搵真實圖示位置
LVM_FIRST = 0x1000
LVM_GETITEMCOUNT = LVM_FIRST + 4
LVM_GETITEMRECT = LVM_FIRST + 14
LVM_GETITEMTEXTW = LVM_FIRST + 115
LVIF_TEXT = 0x0001
LVIR_ICON = 1


class LVITEMW(ctypes.Structure):
    _fields_ = [("mask", wt.UINT), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
                ("state", wt.UINT), ("stateMask", wt.UINT), ("pszText", ctypes.c_void_p),
                ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int), ("lParam", wt.LPARAM),
                ("iIndent", ctypes.c_int), ("iGroupId", ctypes.c_int), ("cColumns", wt.UINT),
                ("puColumns", ctypes.c_void_p), ("piColFmt", ctypes.c_void_p), ("iGroup", ctypes.c_int)]


def _wnd_class(hw):
    b = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hw, b, 256)
    return b.value


def _wnd_children(hw, cls=None):
    out = []
    P = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(h, l):
        out.append(h)
        return True

    try:
        ctypes.windll.user32.EnumChildWindows(hw, P(cb), 0)
    except Exception:
        return []
    return [h for h in out if cls is None or _wnd_class(h) == cls]


def _listview_in(hw):
    u = ctypes.windll.user32
    for dv in _wnd_children(hw, "SHELLDLL_DefView"):
        for c in _wnd_children(dv, "SysListView32"):
            if u.SendMessageW(c, LVM_GETITEMCOUNT, 0, 0) > 0:
                return c
    return None


def _desktop_listview():
    """桌面圖示清單；Win11 換桌布／動態桌布會把 DefView 搬去 WorkerW，所以兩條路都試"""
    u = ctypes.windll.user32
    lv = None
    prog = u.FindWindowW("Progman", None)
    if prog:
        lv = _listview_in(prog)
    if lv:
        return lv
    found = []

    def cb(h, l):
        try:
            if lv_hit[0]:
                return False
            cls = _wnd_class(h)
            if cls in ("WorkerW", "Progman"):
                c = _listview_in(h)
                if c:
                    lv_hit[0] = c
                    return False
        except Exception:
            pass
        return True

    lv_hit = [None]
    try:
        u.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(cb), 0)
    except Exception:
        pass
    return lv_hit[0]


def desktop_icons():
    """由桌面 SysListView 讀返每個圖示嘅名同螢幕位置"""
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    lv = _desktop_listview()
    if not lv:
        return {}
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(lv, ctypes.byref(pid))
    hp = k.OpenProcess(0x8 | 0x10 | 0x20, False, pid.value)
    if not hp:
        return {}
    out = {}
    try:
        buf = k.VirtualAllocEx(hp, 0, 4096, 0x3000, 0x04)
        tbuf = k.VirtualAllocEx(hp, 0, 2048, 0x3000, 0x04)
        n = u.SendMessageW(lv, LVM_GETITEMCOUNT, 0, 0)
        for i in range(n):
            rc = wt.RECT(LVIR_ICON, 0, 0, 0)
            k.WriteProcessMemory(hp, ctypes.c_void_p(buf), ctypes.byref(rc),
                                 ctypes.sizeof(rc), None)
            u.SendMessageW(lv, LVM_GETITEMRECT, i, ctypes.c_void_p(buf))
            got = wt.RECT()
            k.ReadProcessMemory(hp, ctypes.c_void_p(buf), ctypes.byref(got),
                                ctypes.sizeof(got), None)
            rw, rh = got.right - got.left, got.bottom - got.top
            if rw <= 0 or rh <= 0:
                got = wt.RECT(0, 0, S(40), S(40))
                rw, rh = S(40), S(40)
            item = LVITEMW()
            item.mask = LVIF_TEXT
            item.iItem = i
            item.iSubItem = 0
            item.pszText = ctypes.c_void_p(tbuf)
            item.cchTextMax = 512
            k.WriteProcessMemory(hp, ctypes.c_void_p(buf), ctypes.byref(item),
                                 ctypes.sizeof(item), None)
            u.SendMessageW(lv, LVM_GETITEMTEXTW, i, ctypes.c_void_p(buf))
            back = ctypes.create_unicode_buffer(512)
            k.ReadProcessMemory(hp, ctypes.c_void_p(tbuf), ctypes.byref(back),
                                ctypes.sizeof(back), None)
            name = back.value
            if not name:
                continue
            pt = wt.POINT(got.left, got.top)
            u.ClientToScreen(lv, ctypes.byref(pt))
            out[name] = (pt.x, pt.y, rw, rh)
    except Exception:
        log_error(traceback.format_exc())
    finally:
        try:
            k.CloseHandle(hp)
        except Exception:
            pass
    return out


EXPLORER_TITLE_TAIL = (" - 文件资源管理器", " - file explorer", " - 檔案總管", " - 檔案總管")


def _find_explorer_windows(want):
    """搵出標題對得上呢個路徑嘅資源管理器視窗（Win10／Win11 分頁都食）"""
    u = ctypes.windll.user32
    want = os.path.normpath(want or "").lower().rstrip("\\/")
    hits = []

    def cb(h, l):
        try:
            if _wnd_class(h) not in ("CabinetWClass", "ExploreWClass"):
                return True
            b = ctypes.create_unicode_buffer(400)
            u.GetWindowTextW(h, b, 400)
            t = b.value.strip().lower()
            for tail in (" - 文件资源管理器", " - file explorer", " - 檔案總管"):
                if t.endswith(tail):
                    t = t[:-len(tail)].strip()
                    break
            p = os.path.normpath(t).lower().rstrip("\\/") if t else ""
            if p and (p == want or p.startswith(want) or want.startswith(p)):
                hits.append(h)
        except Exception:
            pass
        return True

    try:
        u.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(cb), 0)
    except Exception:
        log_error(traceback.format_exc())
    return hits


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT),
                ("ptMinPosition", wt.POINT), ("ptMaxPosition", wt.POINT),
                ("rcNormalPosition", RECT)]


def _ensure_explorer(path):
    """把目標資料夾視窗叫返上嚟（被最小化就還原），否則圖標座標全部係 -32000"""
    u = ctypes.windll.user32
    want = os.path.normpath(path).lower().rstrip("\\/")
    ok = False
    for h in _find_explorer_windows(want):
        try:
            if u.IsIconic(h):
                wp = WINDOWPLACEMENT()
                wp.length = ctypes.sizeof(WINDOWPLACEMENT)
                if u.GetWindowPlacement(h, ctypes.byref(wp)):
                    wp.showCmd = 1                 # SW_SHOWNORMAL
                    u.SetWindowPlacement(h, ctypes.byref(wp))
                u.ShowWindowAsync(h, 9)
                time.sleep(0.35)
            if u.IsWindowVisible(h) and not u.IsIconic(h):
                u.SetForegroundWindow(h)
                ok = True
        except Exception:
            log_error(traceback.format_exc())
    return ok


def _uia_roots_for(hwnd):
    """資源管理器嘅內容唔喺視窗 UIA 樹下面（Win11 XAML island），所以逐個子視窗都拎出嚟試"""
    try:
        import uiautomation as auto
    except Exception:
        return []
    roots = []
    try:
        roots.append(auto.ControlFromHandle(hwnd))
    except Exception:
        pass
    kids = []

    def cb(h, l):
        kids.append(h)
        return True

    try:
        ctypes.windll.user32.EnumChildWindows(
            hwnd, ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(cb), 0)
    except Exception:
        pass
    for h in kids:
        try:
            if _wnd_class(h) in ("DirectUIHWND", "SHELLDLL_DefView"):
                roots.append(auto.ControlFromHandle(h))
        except Exception:
            continue
    return roots


def _find_item_list(root, limit=900):
    """喺一棵 UIA 樹搵「項目視圖」ListControl（root 本身都可能就係）"""
    try:
        if root.ControlTypeName == "ListControl":
            sub = root.GetChildren()
            if any(k.ControlTypeName in ("ListItemControl", "DataItemControl") for k in sub):
                return root
    except Exception:
        pass
    stack = [(root, 0)]
    guard = 0
    while stack and guard < limit:
        el, d = stack.pop(0)
        guard += 1
        try:
            kids = el.GetChildren()
        except Exception:
            kids = []
        for c in kids:
            try:
                if c.ControlTypeName == "ListControl":
                    sub = c.GetChildren()
                    if any(k.ControlTypeName in ("ListItemControl", "DataItemControl") for k in sub):
                        return c
            except Exception:
                pass
            if d < 8:
                stack.append((c, d + 1))
    return None


def _rect4(r):
    """uiautomation 有時回 Rect 物件、有時回 tuple，統一成 (l, t, r, b)"""
    try:
        return int(r.left), int(r.top), int(r.right), int(r.bottom)
    except Exception:
        pass
    try:
        return int(r[0]), int(r[1]), int(r[2]), int(r[3])
    except Exception:
        return 0, 0, 0, 0


def explorer_icons(path):
    """由已開啟嘅資源管理器視窗讀返每個項目嘅名同螢幕位置"""
    try:
        import uiautomation as auto
    except Exception:
        return {}
    out = {}
    try:
        auto.SetGlobalSearchTimeout(3)
        want = os.path.normpath(path).lower().rstrip("\\/")
        for hwnd in _find_explorer_windows(want):
            if ctypes.windll.user32.IsIconic(hwnd):
                continue
            wr = wt.RECT()
            ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(wr))
            wl, wtp = int(wr.left), int(wr.top)
            ww, wh = int(wr.right) - wl, int(wr.bottom) - wtp
            if ww <= 60 or wh <= 60 or wl < -5000:
                continue
            best = None
            for root in _uia_roots_for(hwnd):
                lst = _find_item_list(root)
                if not lst:
                    continue
                got = {}
                try:
                    items = lst.GetChildren()
                except Exception:
                    continue
                for it in items:
                    try:
                        if it.ControlTypeName not in ("ListItemControl", "DataItemControl"):
                            continue
                        l, t, r, b = _rect4(it.BoundingRectangle)
                        nm = (it.Name or "").strip()
                        if not nm or r - l <= 0:
                            continue
                        if l < wl - 8 or t < wtp - 8 or l > wl + ww:
                            continue
                        # 詳細資料檢視一行好長，只取左邊圖示那格，氣泡才貼得住圖示
                        got[nm] = (l, t, min(r - l, S(72)), min(b - t, S(72)))
                    except Exception:
                        continue
                if got and (best is None or len(got) > len(best)):
                    best = got
            if best:
                out.update(best)
                out["__window__"] = (wl, wtp, ww, wh)
                break
    except Exception:
        log_error(traceback.format_exc())
    return out


def icon_rects(path):
    p = os.path.normpath(path or "").lower()
    if p.endswith("desktop") or p.endswith("桌面"):
        return desktop_icons()
    return explorer_icons(path)


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wt.DWORD)]


def monitors():
    """所有螢幕嘅工作區（避開工作列），按左至右排序"""
    u = ctypes.windll.user32
    out = []
    MI = MONITORINFO

    def cb(hmon, hdc, rect, data):
        try:
            mi = MI()
            mi.cbSize = ctypes.sizeof(MI)
            if u.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                w = mi.rcWork
                out.append((w.left, w.top, w.right, w.bottom))
        except Exception:
            pass
        return True

    try:
        u.EnumDisplayMonitors(None, None, ctypes.WINFUNCTYPE(
            wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(RECT), wt.LPARAM)(cb), 0)
    except Exception:
        log_error(traceback.format_exc())
    out.sort(key=lambda r: (r[0], r[1]))
    return out


def work_area():
    r = RECT()
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
        return r.left, r.top, r.right, r.bottom
    except Exception:
        return 0, 0, ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)


def work_area_at(x, y):
    """包含 (x, y) 嘅螢幕工作區；搵唔到就退回主螢幕"""
    ms = monitors()
    for r in ms:
        if r[0] <= x < r[2] and r[1] <= y < r[3]:
            return r
    if ms:
        return ms[0]
    return work_area()


# ---------------------------------------------------------------- 字體
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BLD = r"C:\Windows\Fonts\msyhbd.ttc"
_font_cache = {}


def get_font(size, bold=False):
    key = (size, bold)
    if key in _font_cache:
        return _font_cache[key]
    try:
        f = ImageFont.truetype(FONT_BLD if bold else FONT_REG, size)
    except Exception:
        try:
            f = ImageFont.truetype("msyh.ttc", size)
        except Exception:
            f = ImageFont.load_default()
    _font_cache[key] = f
    return f


# ---------------------------------------------------------------- 真圖示
class SHFILEINFOW(ctypes.Structure):
    _fields_ = [("hIcon", wt.HICON), ("iIcon", ctypes.c_int), ("dwAttributes", wt.DWORD),
                ("szDisplayName", ctypes.c_wchar * 260), ("szTypeName", ctypes.c_wchar * 80)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP)]


class BITMAP(ctypes.Structure):
    _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long), ("bmHeight", ctypes.c_long),
                ("bmWidthBytes", ctypes.c_long), ("bmPlanes", wt.WORD),
                ("bmBitsPixel", wt.WORD), ("bmBits", ctypes.c_void_p)]


class BIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


SHGFI_ICON = 0x000000100
SHGFI_LARGEICON = 0x000000000


def shell_icon(path):
    """用 Windows Shell 攞返真正嘅檔案／捷徑／資料夾圖示"""
    try:
        info = SHFILEINFOW()
        ctypes.windll.shell32.SHGetFileInfoW(path, 0, ctypes.byref(info),
                                             ctypes.sizeof(info), SHGFI_ICON | SHGFI_LARGEICON)
        if not info.hIcon:
            return None
        ii = ICONINFO()
        if not ctypes.windll.user32.GetIconInfo(info.hIcon, ctypes.byref(ii)):
            return None
        bm = BITMAP()
        ctypes.windll.gdi32.GetObjectW(ii.hbmColor, ctypes.sizeof(BITMAP), ctypes.byref(bm))
        w, h = bm.bmWidth, bm.bmHeight
        if not w or not h:
            return None
        hdc = ctypes.windll.user32.GetDC(0)
        mdc = ctypes.windll.gdi32.CreateCompatibleDC(hdc)
        bih = BIH()
        bih.biSize = ctypes.sizeof(BIH)
        bih.biWidth = w
        bih.biHeight = -h
        bih.biPlanes = 1
        bih.biBitCount = 32
        bih.biCompression = 0
        bih.biSizeImage = w * h * 4
        buf = ctypes.create_string_buffer(w * h * 4)
        ok = ctypes.windll.gdi32.GetDIBits(mdc, ii.hbmColor, 0, h, buf, ctypes.byref(bih), 0)
        ctypes.windll.gdi32.DeleteDC(mdc)
        ctypes.windll.user32.ReleaseDC(0, hdc)
        if ok != h:
            return None
        img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).copy()
        if img.getextrema()[3][1] == 0:
            return None
        return img
    except Exception:
        return None


def thumb_from_image(path, size=64):
    try:
        im = Image.open(path)
        im.load()
        im = im.convert("RGBA")
        w, h = im.size
        if not w or not h:
            return None
        side = min(w, h)
        im = im.crop(((w - side) // 2, (h - side) // 2, (w - side) // 2 + side, (h - side) // 2 + side))
        return im.resize((size, size), Image.LANCZOS)
    except Exception:
        return None


PALETTE = [(59, 108, 246), (242, 116, 58), (18, 169, 126), (180, 92, 240), (224, 69, 92),
           (15, 143, 181), (192, 139, 47), (91, 107, 127), (122, 75, 214), (13, 122, 79)]


def fallback_icon(ext, color, size=64):
    """提取失敗時，畫一個系統款式嘅文件／資料夾圖示"""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = size / 64.0
    if ext == "__folder__":
        d.rounded_rectangle([6 * k, 14 * k, 58 * k, 54 * k], radius=6 * k, fill=(247, 201, 107, 255))
        d.polygon([(6 * k, 20 * k), (26 * k, 20 * k), (30 * k, 26 * k), (6 * k, 26 * k)],
                  fill=(232, 176, 74, 255))
        d.rectangle([6 * k, 26 * k, 58 * k, 50 * k], fill=(247, 201, 107, 255))
    else:
        d.rounded_rectangle([14 * k, 4 * k, 50 * k, 60 * k], radius=4 * k, fill=(255, 255, 255, 255),
                            outline=(210, 210, 210, 255))
        d.polygon([(38 * k, 4 * k), (50 * k, 16 * k), (38 * k, 16 * k)], fill=(232, 232, 232, 255))
        d.rectangle([20 * k, 24 * k, 44 * k, 32 * k], fill=(226, 226, 226, 255))
        d.rectangle([20 * k, 36 * k, 40 * k, 44 * k], fill=(226, 226, 226, 255))
        d.rounded_rectangle([18 * k, 44 * k, 46 * k, 56 * k], radius=3 * k, fill=color + (255,))
        label = (ext or "FILE")[:4].upper()
        try:
            f = ImageFont.truetype("arialbd.ttf", int(6 * k))
        except Exception:
            f = get_font(int(7 * k), True)
        tw = d.textlength(label, font=f)
        d.text((32 * k - tw / 2, 45.5 * k), label, font=f, fill=(255, 255, 255, 255))
    return im


# ---------------------------------------------------------------- 角色
EXT_ROLE = {
    "dwg": ("則師", "📐"), "dxf": ("則師", "📐"), "rvt": ("BIM 佬", "🏗"), "skp": ("3D 佬", "🧊"),
    "pdf": ("合約專員", "📄"), "doc": ("文書", "📝"), "docx": ("文書", "📝"), "rtf": ("文書", "📝"),
    "xls": ("算量員", "📊"), "xlsx": ("算量員", "📊"), "csv": ("算量員", "📊"),
    "ppt": ("匯報專員", "📽"), "pptx": ("匯報專員", "📽"),
    "jpg": ("現場攝影", "📷"), "jpeg": ("現場攝影", "📷"), "heic": ("現場攝影", "📷"), "raw": ("現場攝影", "📷"),
    "png": ("截圖黨", "🖼"), "webp": ("截圖黨", "🖼"), "gif": ("動圖王", "🎞"), "bmp": ("截圖黨", "🖼"),
    "svg": ("圖形佬", "🔺"), "ico": ("圖示佬", "🔹"),
    "mp4": ("紀錄片導演", "🎬"), "mov": ("紀錄片導演", "🎬"), "avi": ("紀錄片導演", "🎬"), "mkv": ("紀錄片導演", "🎬"),
    "mp3": ("錄音筆", "🎙"), "wav": ("錄音筆", "🎙"), "m4a": ("錄音筆", "🎙"), "flac": ("錄音筆", "🎙"),
    "zip": ("收納師", "🗜"), "rar": ("收納師", "🗜"), "7z": ("收納師", "🗜"),
    "exe": ("安裝佬", "🧰"), "msi": ("安裝佬", "🧰"), "apk": ("安裝佬", "📱"),
    "lnk": ("拉客仔", "🔗"), "url": ("拉客仔", "🔗"), "webloc": ("拉客仔", "🔗"),
    "txt": ("簿仔", "📒"), "md": ("簿仔", "📒"), "log": ("長氣公", "🗒"), "ini": ("設定佬", "🔧"),
    "psd": ("設計師", "🎨"), "ai": ("設計師", "🎨"), "sketch": ("設計師", "🎨"),
    "js": ("程序員", "💻"), "json": ("程序員", "💻"), "html": ("程序員", "💻"), "py": ("程序員", "💻"),
    "bat": ("遙控器", "🎛"), "ps1": ("遙控器", "🎛"), "sh": ("遙控器", "🎛"),
    "dll": ("零件", "⚙️"), "tmp": ("臨時工", "🫥"), "bak": ("臨時工", "🫥"),
}

FOLDER_ROLE = [
    (("回收筒", "recycle", "垃圾桶", "trash"), ("街坊", "🗑"), "收埋好多人同好多秘密"),
    (("備份", "backup", "bak", "old", "舊"), ("老鬼", "🗄"), "成日話「以前唔係咁做」"),
    (("final", "完成", "確定", "approved", "收貨"), ("收貨人", "✅"), "最鍾意講「呢個得咗」"),
    (("draft", "草稿", "暫存", "temp", "tmp"), ("草稿精靈", "✏️"), "永遠話「未定稿」"),
    (("圖", "drawing", "圖則", "cad", "dwg"), ("則師房", "📐"), "塞滿 Rev1 到 Rev9"),
    (("相", "photo", "img", "截圖"), ("相簿", "🏞"), "儲咗十年都冇人睇"),
    (("node_modules", "vendor", "libs", "lib"), ("冗員", "🫃"), "存在但冇人知做咩"),
    (("src", "code", "源碼", "代碼"), ("地盤", "🏗"), "入面全部係臨時搭建"),
    (("報價", "quote", "tender", "投標"), ("報價員", "💰"), "一開口就講錢"),
    (("會議", "meeting", "minute", "紀錄"), ("會議紀錄員", "🗂"), "記咗但冇人睇"),
]

QUIRKS = {
    "則師": "改第七版", "合約專員": "第 12.3 條", "算量員": "差 0.3 方", "文書": "格式又錯",
    "現場攝影": "張相唔清", "錄音筆": "冇人聽過", "收納師": "解壓要密碼", "安裝佬": "要重啟",
    "拉客仔": "唔好刪我", "程序員": "我本機行到", "設計師": "再大少少", "簿仔": "冇人睇",
    "長氣公": "寫咗三萬行", "遙控器": "double click 就得", "臨時工": "聽日就冇", "老鬼": "以前唔係咁",
    "收貨人": "呢個得咗", "草稿精靈": "未定稿", "則師房": "Rev9 喺邊", "相簿": "2018 年啲相",
    "冗員": "佔咗 2GB", "地盤": "全部臨時", "報價員": "呢個價唔得", "會議紀錄員": "你冇睇",
    "匯報專員": "第十頁有寫", "截圖黨": "再截多次", "動圖王": "load 唔到",
    "紀錄片導演": "冇人睇", "零件": "唔好郁我", "設定佬": "改一個字就死", "業主": "我唔急",
}

COUNT_BASE = {
    "則師": (60, 420), "BIM 佬": (40, 260), "合約專員": (20, 140), "文書": (80, 600),
    "算量員": (90, 700), "匯報專員": (12, 80), "現場攝影": (20, 180), "截圖黨": (40, 300),
    "動圖王": (10, 90), "紀錄片導演": (5, 45), "錄音筆": (15, 120), "收納師": (6, 60),
    "安裝佬": (4, 35), "拉客仔": (120, 1400), "程序員": (60, 500), "設計師": (40, 260),
    "簿仔": (30, 220), "長氣公": (8, 60), "遙控器": (10, 80), "零件": (200, 1800),
    "老鬼": (2, 25), "收貨人": (20, 160), "草稿精靈": (10, 90), "則師房": (20, 150),
    "相簿": (8, 70), "冗員": (15, 120), "地盤": (10, 90), "報價員": (30, 220),
    "會議紀錄員": (20, 160), "街坊": (30, 240), "業主": (1, 20),
}


def fmt_when(ts):
    if not ts:
        return "好耐之前"
    days = (time.time() - ts) / 86400.0
    if days < 0.04:
        return "今朝"
    if days < 1:
        return "今日"
    if days < 3:
        return "兩日前"
    if days < 8:
        return "上個禮拜"
    if days < 32:
        return "上個月"
    if days < 400:
        return "%d 個月前" % max(2, int(days / 30))
    d = time.localtime(ts)
    return "%d 年 %d 月" % (d.tm_year, d.tm_mon)


def fmt_size(b):
    if not b:
        return ""
    if b < 1024:
        return "%d B" % b
    if b < 1048576:
        return "%d KB" % round(b / 1024)
    if b < 1073741824:
        return "%.1f MB" % (b / 1048576)
    return "%.1f GB" % (b / 1073741824)


class Persona:
    __slots__ = ("name", "short", "ext", "is_dir", "role", "quirk", "lang", "since",
                 "count", "freq", "size_txt", "icon", "chatty", "path",
                 "last_txt", "changed_txt", "made_txt", "items", "dim", "age_days",
                 "_stamp")

    def __init__(self, name, path, is_dir, size, mtime, rnd):
        self.name = name
        self.path = path
        self.is_dir = is_dir
        self.short = self._short(name)
        self.size_txt = fmt_size(size)
        ext = "" if is_dir else (name.rsplit(".", 1)[-1].lower() if "." in name else "")
        self.ext = ext

        role, quirk = self._role(name, ext, is_dir)
        self.role = role
        self.quirk = quirk

        if mtime:
            d = time.localtime(mtime)
            self.since = "%d 年 %d 月" % (d.tm_year, d.tm_mon)
            age_days = max(1, int((time.time() - mtime) / 86400))
        else:
            self.since = "唔記得邊年"
            age_days = 400

        base = COUNT_BASE.get(role, (20, 120))
        cnt = int(round(base[0] + rnd.random() * (base[1] - base[0])))
        if size and size > 100 * 1048576:
            cnt = int(cnt * 1.25)
        self.count = cnt
        self.age_days = age_days
        if FORCE_LANG in ("hk", "cn"):
            self.lang = FORCE_LANG
        else:
            self.lang = "hk" if rnd.random() < 0.56 else "cn"
        self._freq()
        self.chatty = 0.5 + rnd.random() * 0.5
        self.last_txt, self.changed_txt, self.made_txt = "好耐之前", "好耐之前", "好耐之前"
        self.items, self.dim = "", ""
        self._stamp = None
        try:
            st = os.stat(path)
            self.changed_txt = fmt_when(st.st_mtime)
            self.made_txt = fmt_when(getattr(st, "st_ctime", st.st_mtime))
            self.last_txt = fmt_when(st.st_atime)
        except Exception:
            pass
        if is_dir:
            try:
                self.items = str(len(os.listdir(path)))
            except Exception:
                self.items = "一堆"
        elif ext in ("jpg", "jpeg", "png", "webp", "bmp", "gif", "tif", "tiff"):
            try:
                w, h = Image.open(path).size
                self.dim = "%d×%d" % (w, h)
            except Exception:
                pass
        self.icon = self._icon()

    def _freq(self):
        per_day = self.count / float(self.age_days or 400)
        if per_day >= 1:
            self.freq = "幾乎每日" if self.lang == "hk" else "几乎每天"
        elif per_day >= 1 / 7.0:
            self.freq = "每星期幾次" if self.lang == "hk" else "每周几次"
        elif per_day >= 1 / 30.0:
            self.freq = "每個月一兩次" if self.lang == "hk" else "每月一两次"
        else:
            self.freq = "一年幾次" if self.lang == "hk" else "一年几次"

    def set_lang(self, lang):
        self.lang = lang
        self._freq()

    @staticmethod
    def _short(name):
        base = name.rsplit(".", 1)[0] if "." in name else name
        return base if len(base) <= 10 else base[:10] + "…"

    @staticmethod
    def _role(name, ext, is_dir):
        low = name.lower()
        if is_dir:
            for keys, (role, _g), quirk in FOLDER_ROLE:
                if any(k in low for k in keys):
                    return role, quirk
            return "業主", "我唔急"
        if ext in EXT_ROLE:
            role = EXT_ROLE[ext][0]
            return role, QUIRKS.get(role, "……")
        return "無名氏", "我係咩？"

    def _icon(self):
        img = None
        if not self.is_dir and self.ext in ("jpg", "jpeg", "png", "webp", "bmp", "gif", "tif", "tiff"):
            img = thumb_from_image(self.path, 64)
        if img is None:
            img = shell_icon(self.path)
        if img is None:
            color = PALETTE[hash(self.name) % len(PALETTE)]
            img = fallback_icon("__folder__" if self.is_dir else self.ext, color, 64)
        if img.size != (64, 64):
            img = img.resize((64, 64), Image.LANCZOS)
        return img


# ---------------------------------------------------------------- 語料
from 語料庫 import CORPUS, ARCS, pick_line, COOLDOWN, THEMES, theme_list, build_corpus


# ---------------------------------------------------------------- 版面
def wrap_text(text, fnt, max_w):
    lines = []
    buf = ""
    for ch in text:
        if ch == "\n":
            lines.append(buf)
            buf = ""
            continue
        w = fnt.getlength(buf + ch)
        if w > max_w and buf:
            lines.append(buf)
            buf = ch
        else:
            buf += ch
    if buf:
        lines.append(buf)
    return lines or [""]


def card_size(p, msg):
    """先量尺寸：無頭像，只有名 + 氣泡 + 一支小三角"""
    f_name = get_font(S(9))
    f_msg = get_font(S(12))
    LH = S(18)
    MAXW = S(212)
    TRI = S(8)
    PADX = S(2)
    lines = wrap_text(msg, f_msg, MAXW)
    text_w = max([f_msg.getlength(l) for l in lines] + [0])
    name_full = p.short + " · " + p.role
    name_w = f_name.getlength(name_full)
    bw = int(max(min(MAXW, text_w), min(MAXW, name_w))) + S(20)
    return TRI + bw + PADX, S(27) + len(lines) * LH + S(12) + S(4)


def render_card(p, msg, side="left", tail_y=None):
    """畫微信式氣泡（右上邊細字名），三角指向該圖示"""
    f_name = get_font(S(9))
    f_msg = get_font(S(12))
    LH = S(18)
    MAXW = S(212)
    TRI = S(8)
    PADX = S(2)

    lines = wrap_text(msg, f_msg, MAXW)
    text_w = max([f_msg.getlength(l) for l in lines] + [0])
    name_full = p.short + " · " + p.role
    bw = int(max(min(MAXW, text_w), min(MAXW, f_name.getlength(name_full)))) + S(20)
    bh = len(lines) * LH + S(12)
    w = TRI + bw + PADX
    h = S(27) + bh + S(4)

    name_txt = name_full
    max_name = bw - S(14)
    while name_txt and f_name.getlength(name_txt) > max_name:
        name_txt = name_txt[:-1]
    if name_txt and f_name.getlength(name_txt + "…") <= max_name:
        name_txt += "…"

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if side == "right":
        b_left = 0
        b_right = bw
    else:
        b_left = TRI
        b_right = TRI + bw
    b_top = S(27)
    d.rounded_rectangle([b_left, b_top, b_right - 1, b_top + bh - 1],
                        radius=S(6), fill=(233, 233, 234))
    ty = int(max(S(4), min(bh - S(12), (tail_y or 0) - b_top)))
    if side == "right":
        d.polygon([(b_right - 1, b_top + ty), (b_right + TRI - 1, b_top + ty + TRI),
                   (b_right - 1, b_top + ty + TRI * 2)], fill=(233, 233, 234))
        tx = S(10)
    else:
        d.polygon([(b_left + 1, b_top + ty), (b_left - TRI + 1, b_top + ty + TRI),
                   (b_left + 1, b_top + ty + TRI * 2)], fill=(233, 233, 234))
        tx = b_left + S(10)

    d.text((tx, S(6)), name_txt, font=f_name, fill=(143, 143, 143))
    y = b_top + S(6)
    for ln in lines:
        d.text((tx, y), ln, font=f_msg, fill=(26, 26, 26))
        y += LH
    return img, w, h


def _c(hexstr, fallback=(10, 19, 14)):
    try:
        return ImageColor.getrgb(hexstr)
    except Exception:
        return fallback


def wrap_px(text, fnt, max_w):
    """逐字斷行；避免句號、逗號等標點掉到下一行開頭（叫「避頭尾」）"""
    NO_START = "，。、？！；：）】」』…％℃"
    lines, buf = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(buf)
            buf = ""
            continue
        if fnt.getlength(buf + ch) > max_w and buf:
            if ch in NO_START:          # 標點跟住上一行，少少超寬都接受
                buf += ch
                continue
            lines.append(buf)
            buf = ch
        else:
            buf += ch
    if buf:
        lines.append(buf)
    return lines or [""]


def make_share_card(p, text, out_path):
    """3:4 分享卡（1080×1440）：真實圖示 + 今日金句 + 品牌邊框"""
    W, H = 1080, 1440
    img = Image.new("RGB", (W, H), _c(UI_BG))
    d = ImageDraw.Draw(img)

    # 頂部品牌
    base = getattr(sys, "_MEIPASS", APP_DIR)
    try:
        lg = Image.open(os.path.join(base, "logo_512.png")).convert("RGBA").resize((96, 96), Image.LANCZOS)
        img.paste(lg, (72, 62), lg)
    except Exception:
        d.rounded_rectangle([72, 62, 168, 158], radius=20, fill=_c(GREEN))
    d.text((188, 66), "圖標脫口秀", font=get_font(42, True), fill=_c(UI_TXT))
    d.text((190, 124), "I C O N   T A L K   S H O W", font=get_font(18), fill=_c(UI_ACCENT))
    d.text((72, 208), "桌面圖標，自己開麥。", font=get_font(28), fill=_c(UI_MUT))

    # 主卡：先算文字高度，卡片高度跟內容走，唔會一大片空白
    f = get_font(38)
    lines = wrap_px(text, f, 1016 - 112 - 72)
    if len(lines) > 6:
        lines = lines[:6]
        lines[-1] = lines[-1][:-1] + "…"
    meta = "實際檔案 · " + (p.size_txt or "資料夾") + (" · " + p.changed_txt if p.changed_txt else "")
    y_text = 596
    block_h = len(lines) * 62 + 58
    card_bottom = max(760, y_text + block_h + 44)

    d.rounded_rectangle([64, 288, 1016, card_bottom], radius=28,
                        fill=_c(UI_CARD), outline=_c(UI_LINE), width=2)
    try:
        ic = p.icon.resize((168, 168), Image.LANCZOS)
        img.paste(ic, (112, 332), ic)
    except Exception:
        pass
    d.text((308, 344), p.short[:12], font=get_font(42, True), fill=_c(UI_TXT))
    sub = p.role + (" · 資料夾" if p.is_dir else (" · " + (p.ext or "FILE").upper()))
    d.text((310, 402), sub, font=get_font(22), fill=_c(UI_MUT))

    # 「今日金句」小標 + 左側綠色直條（代替引號，任何字體都唔會走位）
    d.text((150, y_text - 44), "今日金句", font=get_font(20, True), fill=_c(GREEN))
    d.rounded_rectangle([112, y_text + 6, 120, y_text + len(lines) * 62 - 12],
                        radius=4, fill=_c(GREEN))
    y = y_text
    for ln in lines:
        d.text((150, y), ln, font=f, fill=_c(UI_TXT))
        y += 62
    d.text((152, y + 14), meta, font=get_font(20), fill=_c(UI_DIM))

    # 卡片下面一排三粒要點，填實版面（同海報同一套語氣）
    chips = ["圖標一動不動", "氣泡貼在原位", "幾秒自動消失"]
    fy = min(1040, max(card_bottom + 52, 940))
    d.text((72, fy), "一打開就係一場桌面劇場", font=get_font(24), fill=_c(UI_MUT))
    cx = 72
    fy2 = fy + 44
    cf = get_font(22)
    for txt in chips:
        cw = int(cf.getlength(txt)) + 44
        d.rounded_rectangle([cx, fy2, cx + cw, fy2 + 56], radius=28,
                            fill=_c(UI_CARD_HI), outline=_c(UI_LINE), width=1)
        d.text((cx + 22, fy2 + 15), txt, font=cf, fill=_c(UI_CHIP_FG))
        cx += cw + 18

    # 頁腳
    d.text((72, 1214), "圖標不動 · 氣泡貼在原位", font=get_font(26), fill=_c(UI_MUT))
    d.text((72, 1272), "Windows 單檔免安裝 · 本機讀取，不上傳", font=get_font(22), fill=_c(UI_DIM))
    d.text((1008, 1272), "ESC 結束", font=get_font(22), fill=_c(UI_DIM), anchor="ra")
    img.save(out_path, "PNG")
    return out_path


# ---------------------------------------------------------------- 彈窗
class Bubble:
    def __init__(self, root, img, w, h, x, y, hold_ms=6500, on_click=None, on_menu=None):
        self.dead = False
        self.root = root
        self.w = w
        self.h = h
        self.x = x
        self.y = y + S(10)
        self.on_click = on_click
        self.on_menu = on_menu
        self.text = ""
        self._jobs = []
        self.img = img
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass
        try:
            self.win.attributes("-toolwindow", True)   # 唔喺 alt-tab 出現
        except Exception:
            pass
        self.win.configure(bg=KEY)
        self.photo = ImageTk.PhotoImage(img)
        self.cv = tk.Canvas(self.win, width=w, height=h, bg=KEY, highlightthickness=0, bd=0)
        self.cv.pack()
        self.item = self.cv.create_image(0, 0, anchor="nw", image=self.photo)
        self.win.geometry("%dx%d+%d+%d" % (w, h, x, self.y))
        self.cv.bind("<Button-1>", self._click)
        self.cv.bind("<Button-3>", self._menu)
        self.cv.bind("<Enter>", lambda e: self.cv.config(cursor="hand2"))
        self.cv.bind("<Leave>", lambda e: self.cv.config(cursor=""))
        self.layered = False
        try:
            self.win.update_idletasks()
            self._noactivate()
            self.layered = ulw_paint(self.win.winfo_id(), img, 0.0)
            if not self.layered:                      # 後備：色鍵透明
                self.win.attributes("-transparentcolor", KEY)
        except Exception:
            log_error(traceback.format_exc())
        self._fade_in(0.0, hold_ms)

    def _noactivate(self):
        """唔搶焦點：你正在打字／拖檔案，氣泡彈出都唔會搶走輸入"""
        try:
            u = ctypes.windll.user32
            hwnd = self.win.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            pass

    def _click(self, e):
        if self.on_click:
            try:
                self.on_click(self)
            except Exception:
                log_error(traceback.format_exc())

    def _menu(self, e):
        if self.on_menu:
            try:
                self.on_menu(self, e.x_root, e.y_root)
            except Exception:
                log_error(traceback.format_exc())

    def _after(self, ms, fn, *a):
        if self.dead:
            return
        try:
            self._jobs.append(self.root.after(ms, fn, *a))
        except Exception:
            pass

    def _cancel_jobs(self):
        for j in self._jobs:
            try:
                self.root.after_cancel(j)
            except Exception:
                pass
        self._jobs = []

    def poke(self, img, w, h, hold_ms=7000):
        """點一下氣泡：換句新話，重新計時"""
        if self.dead:
            return
        self._cancel_jobs()
        self.w = w
        self.h = h
        self.img = img
        try:
            self.photo = ImageTk.PhotoImage(img)
            self.cv.configure(width=w, height=h)
            self.cv.itemconfig(self.item, image=self.photo)
            self.win.geometry("%dx%d+%d+%d" % (w, h, self.x, self.y))
            self.win.update_idletasks()
            if self.layered:
                ulw_paint(self.win.winfo_id(), img, 1.0)
            else:
                self.win.attributes("-alpha", 1.0)
        except Exception:
            return
        self._after(hold_ms, self._fade_out, 1.0)

    def _alpha(self, a):
        if self.dead:
            return False
        try:
            if self.layered:
                return ulw_paint(self.win.winfo_id(), self.img, a)
            self.win.attributes("-alpha", a)
            return True
        except Exception:
            return False

    def _fade_in(self, a, hold_ms):
        if self.dead:
            return
        a = min(1.0, a + 0.18)
        if not self._alpha(a):
            if a >= 1.0:
                self._after(hold_ms, self._fade_out, 1.0)
            else:
                self._after(16, self._fade_in, a, hold_ms)
            return
        if a >= 1.0:
            self._after(hold_ms, self._fade_out, 1.0)
        else:
            self._after(16, self._fade_in, a, hold_ms)

    def _fade_out(self, a):
        if self.dead:
            return
        a -= 0.08
        if a <= 0:
            self.close()
            return
        if not self._alpha(a):
            self.close()
            return
        self._after(20, self._fade_out, a)

    def close(self):
        if self.dead:
            return
        self.dead = True
        self._cancel_jobs()
        try:
            self.win.destroy()
        except Exception:
            pass


# ---------------------------------------------------------------- 全域鍵盤
VK_ESCAPE = 0x1B
VK_F4 = 0x73
VK_MENU = 0x12
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class GlobalKeys(threading.Thread):
    """掛一個全域鍵盤鉤，捕捉 ESC 同 Alt+F4"""
    def __init__(self, on_quit):
        threading.Thread.__init__(self, daemon=True)
        self.on_quit = on_quit
        self.user32 = ctypes.windll.user32
        self.tid = 0
        self.hook = None
        self.user32.CallNextHookEx.argtypes = [wt.HINSTANCE, ctypes.c_int, wt.WPARAM, wt.LPARAM]
        self.user32.CallNextHookEx.restype = wt.LPARAM
        self.proc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_int, wt.WPARAM, wt.LPARAM)(self._hook)

    def _hook(self, n_code, w_param, l_param):
        try:
            if n_code == 0 and w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                alt = self.user32.GetAsyncKeyState(VK_MENU) & 0x8000
                if kb.vkCode == VK_ESCAPE or (kb.vkCode == VK_F4 and alt):
                    self.on_quit()
                    return 1
        except Exception:
            pass
        return self.user32.CallNextHookEx(0, n_code, w_param, l_param)

    def run(self):
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
        self.hook = self.user32.SetWindowsHookExW(13, self.proc, None, 0)
        if not self.hook:
            log_error("SetWindowsHookEx failed: %d" % ctypes.windll.kernel32.GetLastError())
            return
        msg = wt.MSG()
        while self.user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            self.user32.TranslateMessage(ctypes.byref(msg))
            self.user32.DispatchMessageW(ctypes.byref(msg))

    def stop(self):
        """退出前正常拆鉤，唔留低一個殭屍鉤拖慢全系統鍵盤"""
        try:
            if self.hook:
                self.user32.UnhookWindowsHookEx(self.hook)
                self.hook = None
        except Exception:
            log_error(traceback.format_exc())
        try:
            if self.tid:
                self.user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)   # WM_QUIT
        except Exception:
            pass


# ---------------------------------------------------------------- 系統托盤
class _WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", ctypes.c_void_p),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
                ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR)]


class _NID(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT),
                ("uFlags", wt.UINT), ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON),
                ("szTip", ctypes.c_wchar * 128), ("dwState", wt.DWORD),
                ("dwStateMask", wt.DWORD), ("szInfo", ctypes.c_wchar * 256),
                ("uVersion", wt.UINT), ("szInfoTitle", ctypes.c_wchar * 64),
                ("dwInfoFlags", wt.DWORD), ("guidItem", ctypes.c_byte * 16),
                ("hBalloonIcon", wt.HICON)]


class TrayIcon(threading.Thread):
    """托盤圖標：右鍵選單、雙擊還原面板；訊息-only 視窗收托盤回調"""
    WM_TRAY = 0x8001

    def __init__(self, on_event, tip="圖標脫口秀"):
        threading.Thread.__init__(self, daemon=True)
        self.on_event = on_event
        self.tip = tip
        self.tid = 0
        self.hwnd = None
        self.nid = None
        self._taskbar_msg = 0

    def _icon_handle(self):
        base = getattr(sys, "_MEIPASS", APP_DIR)
        p = os.path.join(base, "圖標脫口秀.ico")
        u = ctypes.windll.user32
        u.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT,
                                 ctypes.c_int, ctypes.c_int, wt.UINT]
        u.LoadImageW.restype = wt.HANDLE
        h = u.LoadImageW(None, p, 1, 0, 0, 0x0010 | 0x0040)
        if not h:
            h = u.LoadIconW(None, ctypes.c_void_p(32512))   # IDI_APPLICATION
        return h

    def _wndproc(self, hw, msg, wp, lp):
        u = ctypes.windll.user32
        if msg == self.WM_TRAY:
            ev = lp & 0xFFFF
            if ev == 0x0205:                                # WM_RBUTTONUP
                pt = wt.POINT()
                u.GetCursorPos(ctypes.byref(pt))
                self.on_event("menu", pt.x, pt.y)
            elif ev in (0x0202, 0x0203):                    # 左鍵單／雙擊
                self.on_event("show", 0, 0)
            return 0
        if msg == self._taskbar_msg and self.nid is not None:
            ctypes.windll.shell32.Shell_NotifyIconW(0, ctypes.byref(self.nid))
            return 0
        if msg == 0x0002:                                   # WM_DESTROY
            u.PostQuitMessage(0)
            return 0
        return u.DefWindowProcW(hw, msg, wp, lp)

    def run(self):
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        self.tid = k.GetCurrentThreadId()
        hinst = k.GetModuleHandleW(None)
        proc_t = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        self._proc = proc_t(self._wndproc)
        u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        u.DefWindowProcW.restype = ctypes.c_ssize_t
        wc = _WNDCLASSW()
        wc.lpfnWndProc = ctypes.cast(self._proc, ctypes.c_void_p)
        wc.hInstance = hinst
        wc.lpszClassName = "IconTalkTrayWnd"
        if not u.RegisterClassW(ctypes.byref(wc)):
            log_error("Tray RegisterClassW failed: %d" % k.GetLastError())
            return
        u.CreateWindowExW.restype = wt.HWND
        # Win11 工作列唔認 message-only 視窗嘅托盤圖標，要用真實但永不 ShowWindow 嘅隱藏視窗
        self.hwnd = u.CreateWindowExW(0, "IconTalkTrayWnd", "IconTalkTray", 0,
                                      0, 0, 0, 0, None, None, hinst, None)
        if not self.hwnd:
            log_error("Tray CreateWindowExW failed: %d" % k.GetLastError())
            return
        self._taskbar_msg = u.RegisterWindowMessageW("TaskbarCreated")
        nid = _NID()
        nid.cbSize = ctypes.sizeof(_NID)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = 0x1 | 0x2 | 0x4                        # MESSAGE|ICON|TIP
        nid.uCallbackMessage = self.WM_TRAY
        nid.hIcon = self._icon_handle()
        nid.szTip = self.tip
        self.nid = nid
        if not ctypes.windll.shell32.Shell_NotifyIconW(0, ctypes.byref(nid)):
            log_error("Shell_NotifyIconW ADD failed: %d" % k.GetLastError())
            return
        msg = wt.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    def balloon(self, title, text):
        if self.nid is None:
            return
        try:
            nid = _NID()
            nid.cbSize = ctypes.sizeof(_NID)
            nid.hWnd = self.hwnd
            nid.uID = 1
            nid.uFlags = 0x10                               # NIF_INFO
            nid.szInfo = text[:255]
            nid.szInfoTitle = title[:63]
            nid.dwInfoFlags = 1                             # NIIF_INFO
            ctypes.windll.shell32.Shell_NotifyIconW(1, ctypes.byref(nid))
        except Exception:
            log_error(traceback.format_exc())

    def stop(self):
        try:
            if self.nid is not None:
                ctypes.windll.shell32.Shell_NotifyIconW(2, ctypes.byref(self.nid))
                self.nid = None
        except Exception:
            log_error(traceback.format_exc())
        try:
            if self.tid:
                ctypes.windll.user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)
        except Exception:
            pass


# ---------------------------------------------------------------- 主程式
DEMO = [
    ("則師圖_Rev7.dwg", 2100, 8400000), ("標書_最終版_v3_真最終.pdf", 380, 12600000),
    ("報價單_2026.xlsx", 40, 86000), ("現場相_鋼筋驗收.jpg", 6, 3900000),
    ("老細語音_20260912.mp3", 90, 640000), ("安裝程式_setup.exe", 640, 42000000),
    ("公司網站捷徑.lnk", 1200, 1800), ("備份_2025.zip", 700, 2100000000),
    ("會議記錄_草稿.docx", 3, 42000), ("OT之夜_片段.mp4", 260, 480000000),
    ("node_modules", 900, 0), ("圖則暫存", 150, 0),
]


# ---------- 品牌色（同 Logo／海報一致）：單一淺色 ----------
PALETTES = {
    "light": dict(
        bg="#F7FBF8", card="#FFFFFF", card_hi="#E7F6ED", line="#C8E2D2",
        txt="#0A2A1B", mut="#54735F", dim="#7C9689",
        green="#07A94F", green_dk="#04893D",
        accent="#0C8B4E", label="#3C6A55", path="#123B28",
        btn_fg="#123B28", chip_fg="#0A5A35", link="#078C4D", lang_txt="#2C6A4E",
        tip_bg="#E3F6EA", tip_line="#A6DBBD", tip_txt="#0A5A35",
        board_bg="#E3F6EA", board_line="#A6DBBD", board_txt="#06803F",
        bar_dark=0,
    ),
}
UI_KEY = "light"
UI_BG = UI_CARD = UI_CARD_HI = UI_LINE = UI_TXT = UI_MUT = UI_DIM = ""
GREEN = GREEN_DK = UI_ACCENT = UI_LABEL = UI_PATH = ""
UI_BTN_FG = UI_CHIP_FG = UI_LINK = UI_LANG = UI_WHITE = ""
TIP_BG = TIP_LINE = TIP_TXT = BOARD_BG = BOARD_LINE = BOARD_TXT = ""
BAR_DARK = 0


def apply_palette(key):
    """單一淺色品牌色"""
    global UI_KEY, UI_BG, UI_CARD, UI_CARD_HI, UI_LINE, UI_TXT, UI_MUT, UI_DIM
    global GREEN, GREEN_DK, UI_ACCENT, UI_LABEL, UI_PATH, UI_BTN_FG, UI_CHIP_FG
    global UI_LINK, UI_LANG, UI_WHITE, TIP_BG, TIP_LINE, TIP_TXT
    global BOARD_BG, BOARD_LINE, BOARD_TXT, BAR_DARK
    p = PALETTES.get(key) or PALETTES["light"]
    UI_KEY = key if key in PALETTES else "light"
    UI_BG = p["bg"]
    UI_CARD = p["card"]
    UI_CARD_HI = p["card_hi"]
    UI_LINE = p["line"]
    UI_TXT = p["txt"]
    UI_MUT = p["mut"]
    UI_DIM = p["dim"]
    GREEN = p["green"]
    GREEN_DK = p["green_dk"]
    UI_ACCENT = p["accent"]
    UI_LABEL = p["label"]
    UI_PATH = p["path"]
    UI_BTN_FG = p["btn_fg"]
    UI_CHIP_FG = p["chip_fg"]
    UI_LINK = p["link"]
    UI_LANG = p["lang_txt"]
    UI_WHITE = "#FFFFFF"
    TIP_BG = p["tip_bg"]
    TIP_LINE = p["tip_line"]
    TIP_TXT = p["tip_txt"]
    BOARD_BG = p["board_bg"]
    BOARD_LINE = p["board_line"]
    BOARD_TXT = p["board_txt"]
    BAR_DARK = p["bar_dark"]


apply_palette("light")

_LOGO_IMG = None


class App:
    # ---------- 共用繪圖 ----------
    def _rr(self, x1, y1, x2, y2, r, fill, outline="", width=0, tags=""):
        """圓角矩形（單一 polygon，方便 tag_bind）"""
        import math
        r = max(1, min(r, abs(x2 - x1) / 2.0, abs(y2 - y1) / 2.0))
        pts = []
        for cx, cy, a0 in ((x2 - r, y1 + r, 270), (x2 - r, y2 - r, 0),
                           (x1 + r, y2 - r, 90), (x1 + r, y1 + r, 180)):
            for i in range(9):
                a = math.radians(a0 + 90.0 * i / 8)
                pts.append((S(cx + r * math.cos(a)), S(cy + r * math.sin(a))))
        return self.cv.create_polygon(pts, fill=fill, outline=outline or fill,
                                      width=width, tags=tags)

    def _set_icon(self):
        """標題欄與工作列用真實 Logo（不用 Tk 預設羽毛）"""
        try:
            base = getattr(sys, "_MEIPASS", APP_DIR)
            im = Image.open(os.path.join(base, "logo_512.png")).convert("RGBA")
            im = im.resize((64, 64), Image.LANCZOS)
            self._icon_img = ImageTk.PhotoImage(im)
            self.root.iconphoto(True, self._icon_img)
        except Exception:
            log_error(traceback.format_exc())

    def _logo(self, x, y, size):
        """貼真實 Logo（缺檔就畫個綠圓頂住）"""
        global _LOGO_IMG
        try:
            if _LOGO_IMG is None or _LOGO_IMG.width() != size:
                base = getattr(sys, "_MEIPASS", APP_DIR)
                img = Image.open(os.path.join(base, "logo_512.png")).convert("RGBA")
                img = img.resize((size, size), Image.LANCZOS)
                _LOGO_IMG = ImageTk.PhotoImage(img)
            self.cv.create_image(S(x), S(y), image=_LOGO_IMG, anchor="nw", tags="logo")
        except Exception:
            self.cv.create_oval(S(x), S(y), S(x + size / 2.0), S(y + size / 2.0),
                                fill=GREEN, outline="")

    def __init__(self, folder=None):
        global FORCE_LANG
        self.cfg = self._load_cfg()
        apply_palette("light")
        self.texts = {}
        self.in_panel = False
        self.root = tk.Tk()
        self.root.title("圖標脫口秀")
        self.root.configure(bg=UI_BG)
        self.root.resizable(False, False)
        self.panel_w = S(340)
        self.panel_h = S(258)
        self.choose_w = S(400)
        self.choose_h = S(318)
        self.lang = self._load_lang()
        self._tip_until = 0
        self._pending_sub = ""
        FORCE_LANG = self.lang
        self.wa = work_area()
        self.folder = os.path.abspath(folder) if folder else ""
        if os.path.isfile(self.folder):
            self.folder = os.path.dirname(self.folder)
        try:
            self.root.attributes("-topmost", True)
        except Exception:
            pass
        self._set_icon()
        try:  # 標題欄跟隨品牌底色（重色深、輕色淺）；map 後可能被重置，多刷幾次
            self._bar_theme()
            for ms in (200, 600, 1200):
                self.root.after(ms, self._bar_theme)
        except Exception:
            pass

        self.personas = []
        self.cards = []
        self.icon_map = {}
        self.queue_lines = []
        self.beats = 0
        self.paused = False
        self.quitting = False
        self.rnd = random.Random()
        self.last_speaker = None
        self.recent = {}
        self.after_id = None
        self.golden = None            # 今日最想分享嘅一句
        self._q = queue.Queue()       # 背景工作 → 主執行緒嘅交收通道
        self._scan_busy = False
        self._tick_id = None
        self.mute = self._load_mute()
        self.limit = self._load_limit()
        self.hold, self.gap, self.max_cards = self._load_pace()
        self.custom, self._custom_mt = load_custom(CUSTOM_PATH)
        self.record = []              # 今日聊天紀錄（匯出用）
        self.theme = "all"            # 主題一律內部混合，介面唔再顯示
        self.corpus = build_corpus(None if self.theme == "all" else self.theme)

        if self.folder and os.path.isdir(self.folder):
            self._to_panel(start=True)
        else:
            self.folder = ""
            self._show_chooser()

        self.root.report_callback_exception = lambda *a: log_error("".join(traceback.format_exception(*a)))
        self.root.protocol("WM_DELETE_WINDOW", self._hide_to_tray)
        self.root.bind("<Escape>", lambda e: self.quit())

        self.keys = GlobalKeys(self._request_quit)
        self.keys.start()
        self.tray = TrayIcon(lambda ev, x, y: self._q.put((self._tray_event, (ev, x, y))))
        self.tray.start()
        self.root.after(120, self._poll_quit)
        self.root.after(80, self._pump)          # 背景掃描交收
        self._schedule_tick()

    # --------------------------------------------------- 背景工作
    def _bg(self, fn, cb):
        """喺背景跑 fn()，結果交返主執行緒執行 cb(result)"""
        def work():
            try:
                out = fn()
            except Exception:
                log_error(traceback.format_exc())
                out = None
            try:
                self._q.put((cb, out))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _pump(self):
        while True:
            try:
                cb, arg = self._q.get_nowait()
            except queue.Empty:
                break
            try:
                cb(arg)
            except Exception:
                log_error(traceback.format_exc())
        if not self.quitting:
            try:
                self.root.after(80, self._pump)
            except Exception:
                pass

    def _schedule_tick(self):
        if self.quitting:
            return
        try:
            self._tick_id = self.root.after(20000, self._tick)
        except Exception:
            self._tick_id = None

    def _tick(self):
        """每 20 秒：重讀圖示位置（拖動／新檔／換縮放都跟得上），順手睇資料夾有無變"""
        self._tick_id = None
        if self.quitting:
            return
        try:
            mt = os.path.getmtime(CUSTOM_PATH)
        except Exception:
            mt = 0
        if mt != self._custom_mt:
            self.custom, self._custom_mt = load_custom(CUSTOM_PATH)
        try:      # 標題欄色自癒：万一被系統重置，20 秒內刷回
            self._bar_theme()
        except Exception:
            pass
        if not self.paused and self.personas:
            self.refresh_icons(quiet=True)
            if self.folder and os.path.isdir(self.folder):
                self._rescan_quiet()
        self._schedule_tick()

    # --------------------------------------------------- 揀路徑
    def _bar_theme(self):
        """標題欄固定淺色（Win10 1809+／Win11）"""
        try:
            u = ctypes.windll.user32
            hwnd = u.GetAncestor(self.root.winfo_id(), 2)  # GA_ROOT
            if not hwnd:
                hwnd = self.root.winfo_id()
            dark = ctypes.c_int(1 if BAR_DARK else 0)
            for attr in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(dark), ctypes.sizeof(dark))
            u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)  # SWP_NOMOVE|NOSIZE|NOZORDER|FRAMECHANGED
        except Exception:
            log_error(traceback.format_exc())

    def _center(self, w, h):
        x0, y0, x1, y1 = self.wa
        return max(x0 + S(10), (x0 + x1 - w) // 2), max(y0 + S(10), (y0 + y1 - h) // 2)

    def _show_chooser(self):
        self.in_panel = False
        self.texts = {}
        W, H = self.choose_w, self.choose_h
        cx, cy = self._center(W, H)
        self.root.geometry("%dx%d+%d+%d" % (W, H, cx, cy))
        self.cv = tk.Canvas(self.root, width=W, height=H, bg=UI_BG, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.create_rectangle(0, 0, W - 1, H - 1, fill=UI_BG, outline=UI_LINE)

        # 品牌頭
        self._logo(16, 12, S(28))
        self.cv.create_text(S(54), S(18), anchor="w", text="圖標脫口秀",
                            font=("Microsoft YaHei UI", -S(14), "bold"), fill=UI_TXT)
        self.cv.create_text(S(54), S(41), anchor="w",
                            text="I C O N   T A L K   S H O W",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_ACCENT)
        self.cv.create_text(S(16), S(55), anchor="w",
                            text="選一個資料夾，裡面每個圖標都會開口聊天",
                            font=("Microsoft YaHei UI", -S(8)), fill=UI_MUT)

        self._rr(16, 64, 384, 102, 10, UI_CARD, UI_LINE)
        self.cv.create_text(S(28), S(83), anchor="w", text="尚未選擇資料夾",
                            font=("Microsoft YaHei UI", -S(8)), fill=UI_PATH, tags="cpath")

        hits = []

        def chip(key, label, x, y, w, cur, cmd, strong=False, h=26):
            sel = (key == cur)
            bg = GREEN if sel else (UI_CARD_HI if strong else UI_CARD)
            fg = UI_WHITE if sel else (UI_CHIP_FG if strong else UI_MUT)
            outline = GREEN_DK if sel else UI_LINE
            tag = "chip_%s_%s" % (cmd[1], key)
            self._rr(x, y, x + w, y + h, h / 2.0, bg, outline, 1, tags=tag)
            self.cv.create_text(S(x + w / 2.0), S(y + h / 2.0), text=label, fill=fg,
                                font=("Microsoft YaHei UI", -S(7), "bold" if sel else "normal"),
                                tags=tag)
            hits.append((S(x), S(y), S(x + w), S(y + h), lambda k=key: cmd[0](k)))
            self.cv.tag_bind(tag, "<Enter>", lambda e: self.cv.config(cursor="hand2"))
            self.cv.tag_bind(tag, "<Leave>", lambda e: self.cv.config(cursor=""))
            return w

        # 右上：語言（單一淺色，無外觀切換）
        self.cv.create_text(S(16), S(121), anchor="w", text="語言",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_LABEL)
        x = 52
        for key, label in lang_list():
            w = 34 + len(label) * 8
            x += chip(key, label, x, 108, w, self.lang, (self._chooser_lang, "lg"), strong=True) + 6
        self.cv.create_text(S(300), S(121), anchor="w",
                            text="混合＝粵普各一",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_DIM)

        def btn(tag, label, x, w, cmd, primary=False):
            self._rr(x, 146, x + w, 176, 10,
                     GREEN if primary else UI_CARD_HI,
                     GREEN_DK if primary else UI_LINE, 1 if primary else 0, tags=tag)
            self.cv.create_text(S(x + w / 2), S(161), text=label,
                                fill=UI_WHITE if primary else UI_BTN_FG,
                                font=("Microsoft YaHei UI", -S(8), "bold" if primary else "normal"),
                                tags=tag)
            hits.append((S(x), S(146), S(x + w), S(176), cmd))
            self.cv.tag_bind(tag, "<Enter>", lambda e: self.cv.config(cursor="hand2"))
            self.cv.tag_bind(tag, "<Leave>", lambda e: self.cv.config(cursor=""))

        btn("btn_pick", "選擇資料夾", 16, 110, self._chooser_pick)
        btn("btn_go", "開始聊天", 132, 116, self._chooser_go, primary=True)

        # 第一次使用提示
        tip_y = 188
        self._rr(16, tip_y, 384, tip_y + 34, 10, TIP_BG, TIP_LINE)
        self.cv.create_rectangle(S(16), S(tip_y + 8), S(19), S(tip_y + 26),
                                 fill=GREEN, outline="")
        self.cv.create_text(S(30), S(tip_y + 10), anchor="w",
                            text="第一次使用：① 選資料夾　② 選語言　③ 按「開始聊天」",
                            font=("Microsoft YaHei UI", -S(7), "bold"), fill=TIP_TXT)
        self.cv.create_text(S(30), S(tip_y + 25), anchor="w",
                            text="聊天氣泡貼在圖標原位旁邊，幾秒後自動消失；隨時按 ESC 結束",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_MUT)

        self.cv.create_text(S(16), S(236), anchor="w",
                            text="也可以把資料夾直接拖到本程式圖標上",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_DIM)
        self.cv.create_text(S(16), S(252), anchor="w", text="只用示範名單試試效果",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_LINK, tags="lnk_demo")
        self.cv.tag_bind("lnk_demo", "<Enter>", lambda e: self.cv.config(cursor="hand2"))
        self.cv.tag_bind("lnk_demo", "<Leave>", lambda e: self.cv.config(cursor=""))
        hits.append((S(16), S(246), S(220), S(262), self._chooser_demo))
        self.cv.create_text(S(16), S(268), anchor="w",
                            text="全部在本機讀取，不會上傳",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_DIM)
        self.cv.create_text(S(16), S(284), anchor="w",
                            text="按 ESC 或 Alt+F4 結束",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_DIM)
        self.cv.create_text(S(16), S(300), anchor="w",
                            text="想改人數上限／靜音名單，開始後在面板右下「設定」",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_DIM)

        self.root.bind("<Return>", lambda e: self._chooser_go())

        # 拖動＋座標命中路由（canvas tag_bind 點擊會派錯 item，改用命中表）
        self._chooser_hits = hits
        self.cv.bind("<Button-1>", self._chooser_click)
        self.cv.bind("<B1-Motion>", self._drag_move)
        if self.folder:
            self.cv.itemconfig("cpath", text=self._short_path(self.folder))
        self.root.after(50, self._bar_theme)
        self.root.after(300, self._bar_theme)

    def _chooser_click(self, e):
        for x1, y1, x2, y2, fn in reversed(getattr(self, "_chooser_hits", [])):
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                fn()
                return
        self._drag_start(e)

    def _chooser_pick(self):
        p = filedialog.askdirectory(title="選一個資料夾，裡面的圖標會變成一群人")
        if not p:
            return
        self.folder = os.path.abspath(p)
        self.cv.itemconfig("cpath", text=self._short_path(self.folder), fill=UI_PATH)

    def _chooser_go(self):
        if not self.folder or not os.path.isdir(self.folder):
            self._chooser_pick()
            if not self.folder:
                return
        self._to_panel(start=True)

    def _chooser_demo(self):
        self._to_panel(start=False)
        self.start_demo()

    def _chooser_theme(self, key):
        if key == self.theme:
            return
        self._set_theme(key, silent=True)
        folder = self.folder
        self._show_chooser()
        if folder:
            self.cv.itemconfig("cpath", text=self._short_path(folder), fill=UI_PATH)

    def _chooser_lang(self, key):
        if key == self.lang:
            return
        self._set_lang(key, silent=True)
        folder = self.folder
        self._show_chooser()
        if folder:
            self.cv.itemconfig("cpath", text=self._short_path(folder), fill=UI_PATH)

    def _to_panel(self, start=False):
        x0, y0, x1, y1 = self.wa
        if getattr(self, "cv", None) is not None:
            try:
                self.cv.destroy()
            except Exception:
                pass
        self.root.geometry("%dx%d+%d+%d" % (self.panel_w, self.panel_h,
                                            x1 - self.panel_w - S(18), y0 + S(18)))
        self._build_panel()
        if start:
            self._save_last()
            self.start_folder(self.folder)

    # --------------------------------------------------- 介面
    def _build_panel(self):
        self.in_panel = True
        W, H = self.panel_w, self.panel_h
        self.cv = tk.Canvas(self.root, width=W, height=H, bg=UI_BG, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.create_rectangle(0, 0, W - 1, H - 1, fill=UI_BG, outline=UI_LINE)

        self._logo(16, 12, S(28))
        self.cv.create_text(S(54), S(18), anchor="w", text="圖標脫口秀",
                            font=("Microsoft YaHei UI", -S(14), "bold"), fill=UI_TXT)
        self.cv.create_text(S(16), S(44), anchor="w", text="尚未選擇資料夾",
                            font=("Microsoft YaHei UI", -S(8)), fill=UI_MUT, tags="folder")
        self.cv.create_text(S(16), S(64), anchor="w", text="",
                            font=("Microsoft YaHei UI", -S(8), "bold"),
                            fill=(BOARD_TXT if UI_KEY == "light" else "#BFE7CF"), tags="stat")
        self.cv.create_text(S(16), S(84), anchor="w", text="",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_MUT, tags="sub")

        self.cv.create_text((W - S(16)), S(20), anchor="e",
                            text="語言：%s" % self._lang_label(),
                            font=("Microsoft YaHei UI", -S(8)), fill=UI_LANG,
                            tags="lang")
        self.cv.tag_bind("lang", "<Button-1>", lambda e: self._lang_menu(self.cv))
        self.cv.tag_bind("lang", "<Enter>", lambda e: self.cv.config(cursor="hand2"))
        self.cv.tag_bind("lang", "<Leave>", lambda e: self.cv.config(cursor=""))

        def mk_btn(tag, label, x, cmd, w=92, primary=False):
            self._rr(x, 100, x + w, 128, 9,
                     GREEN if primary else UI_CARD_HI,
                     GREEN_DK if primary else UI_LINE, 0 if primary else 1, tags=tag)
            self.cv.create_text(S(x + w / 2), S(114), text=label,
                                fill=UI_WHITE if primary else UI_BTN_FG,
                                font=("Microsoft YaHei UI", -S(8), "bold" if primary else "normal"),
                                tags=tag)
            self.cv.tag_bind(tag, "<Button-1>", lambda e: cmd())
            self.cv.tag_bind(tag, "<Enter>", lambda e: self.cv.config(cursor="hand2"))
            self.cv.tag_bind(tag, "<Leave>", lambda e: self.cv.config(cursor=""))

        mk_btn("btn_open", "更換資料夾", 16, self.choose_folder, 96)
        mk_btn("btn_pause", "暫停", 120, self.toggle_pause, 78)
        mk_btn("btn_halt", "結束", 206, self._request_quit, 78, primary=True)

        self._rr(16, 134, 324, 162, 9, BOARD_BG, BOARD_LINE, 1, tags="btn_board")
        self.cv.create_text(S(170), S(148), text="重新對位 · 貼回真實圖標", fill=BOARD_TXT,
                            font=("Microsoft YaHei UI", -S(8), "bold"), tags="btn_board")
        self.cv.tag_bind("btn_board", "<Button-1>", lambda e: self.reanchor())
        self.cv.tag_bind("btn_board", "<Enter>", lambda e: self.cv.config(cursor="hand2"))
        self.cv.tag_bind("btn_board", "<Leave>", lambda e: self.cv.config(cursor=""))

        # 成員／靜音設定（一條可點嘅膠囊，一次搞兩樣）
        self._rr(16, 168, 324, 196, 9, UI_CARD, UI_LINE, 1, tags="btn_cfg")
        self.cv.create_text(S(26), S(182), anchor="w",
                            text=self._cfg_text(),
                            font=("Microsoft YaHei UI", -S(8)), fill=UI_CHIP_FG, tags=("btn_cfg", "cfg"))
        self.cv.create_text(S(308), S(182), anchor="e", text="設定 ›",
                            font=("Microsoft YaHei UI", -S(7), "bold"), fill=GREEN, tags="btn_cfg")
        self.cv.tag_bind("btn_cfg", "<Button-1>", lambda e: self._cfg_menu(self.cv))
        self.cv.tag_bind("btn_cfg", "<Enter>", lambda e: self.cv.config(cursor="hand2"))
        self.cv.tag_bind("btn_cfg", "<Leave>", lambda e: self.cv.config(cursor=""))

        self.cv.create_text(S(16), S(208), anchor="w", text="按 ESC 或 Alt+F4 結束",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_DIM)
        self.cv.create_text(S(324), S(208), anchor="e", text="分享今天金句 ›",
                            font=("Microsoft YaHei UI", -S(7), "bold"), fill=UI_LINK, tags="lnk_share")
        self.cv.tag_bind("lnk_share", "<Button-1>", lambda e: self.share_card())
        self.cv.tag_bind("lnk_share", "<Enter>", lambda e: self.cv.config(cursor="hand2"))
        self.cv.tag_bind("lnk_share", "<Leave>", lambda e: self.cv.config(cursor=""))
        self.cv.create_text(S(16), S(226), anchor="w", text="使用次數按類型／年齡／大小推算",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_DIM)
        self.cv.create_text(S(16), S(240), anchor="w", text="點一下氣泡，可以聽佢講多一句",
                            font=("Microsoft YaHei UI", -S(7)), fill=UI_DIM)

        # 還原既有文字（換皮重繪時不丟狀態）
        for tag, txt in list(getattr(self, "texts", {}).items()):
            if tag in ("folder", "stat", "sub", "lang", "theme", "cfg") and txt:
                try:
                    self.cv.itemconfig(tag, text=txt)
                except Exception:
                    pass

        # 拖動
        self.cv.bind("<Button-1>", self._drag_start)
        self.cv.bind("<B1-Motion>", self._drag_move)
        self.root.after(50, self._bar_theme)
        self.root.after(300, self._bar_theme)

    def _drag_start(self, e):
        self._dx, self._dy = e.x, e.y

    def _drag_move(self, e):
        x = self.root.winfo_x() + e.x - self._dx
        y = self.root.winfo_y() + e.y - self._dy
        self.root.geometry("+%d+%d" % (x, y))

    def set_text(self, tag, text):
        if tag == "sub" and getattr(self, "_tip_until", 0) > time.time():
            self._pending_sub = text
            return
        if not hasattr(self, "texts"):
            self.texts = {}
        self.texts[tag] = text
        try:
            self.cv.itemconfig(tag, text=text)
        except Exception:
            pass

    def _end_tip(self):
        self._tip_until = 0
        try:
            self.set_text("sub", getattr(self, "_pending_sub", "") or "他們開始自己聊天…")
        except Exception:
            pass

    # --------------------------------------------------- 設定
    def _load_cfg(self):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                v = json.load(f)
                return v if isinstance(v, dict) else {}
        except Exception:
            return {}

    def _load_last(self):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f).get("folder", "")
        except Exception:
            return ""

    def _load_theme(self):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                th = json.load(f).get("theme", "all")
                return th if th in dict(theme_list()) else "all"
        except Exception:
            return "all"

    def _load_lang(self):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                lg = json.load(f).get("lang", "mix")
                return lg if lg in dict(lang_list()) else "mix"
        except Exception:
            return "mix"

    # ---------- 成員上限／靜音名單 ----------
    def _load_mute(self):
        try:
            v = self.cfg.get("mute", [])
            if isinstance(v, str):
                v = v.replace("，", ",").replace("\n", ",").split(",")
            if not isinstance(v, list):
                return []
            return [str(x).strip() for x in v if str(x).strip()][:60]
        except Exception:
            return []

    def _load_limit(self):
        try:
            n = int(self.cfg.get("limit", 40))
        except Exception:
            n = 40
        return max(6, min(200, n))

    def _load_pace(self):
        def num(key, default, lo, hi):
            try:
                v = int(self.cfg.get(key, default))
            except Exception:
                v = default
            return max(lo, min(hi, v))
        return (num("hold", 7000, 3000, 15000),
                num("gap", 2200, 800, 6000),
                num("cards", 3, 1, 3))

    def _set_pace(self, key, val):
        if key == "hold":
            self.hold = max(3000, min(15000, int(val)))
        elif key == "gap":
            self.gap = max(800, min(6000, int(val)))
        else:
            self.max_cards = max(1, min(3, int(val)))
        self._save_last()
        self.set_text("sub", "已更新節奏設定")

    def _cfg_text(self):
        lst = getattr(self, "mute", [])
        if lst:
            return "成員 %d 位 · 靜音 %d 個" % (getattr(self, "limit", 40), len(lst))
        return "成員 %d 位 · 靜音：未設" % getattr(self, "limit", 40)

    def _cfg_menu(self, widget):
        m = tk.Menu(widget, tearoff=0)
        lim = tk.Menu(m, tearoff=0)
        for n in (12, 24, 40, 60, 100):
            lim.add_radiobutton(label="%d 位" % n, command=lambda k=n: self._set_limit(k))
        m.add_cascade(label="成員上限", menu=lim)

        def pace_menu(label, key, cur, options):
            sub = tk.Menu(m, tearoff=0)
            var = tk.IntVar(value=cur)
            for val, txt in options:
                sub.add_radiobutton(label=txt, value=val, variable=var,
                                    command=lambda k=key, v=val: self._set_pace(k, v))
            m.add_cascade(label=label, menu=sub)

        pace_menu("氣泡停留", "hold", self.hold,
                  [(4000, "短 · 約 4 秒"), (7000, "標準 · 約 7 秒"), (10000, "長 · 約 10 秒")])
        pace_menu("出話間隔", "gap", self.gap,
                  [(1200, "快 · 約 1.2 秒"), (2200, "標準 · 約 2.2 秒"), (3500, "慢 · 約 3.5 秒")])
        pace_menu("同時氣泡", "cards", self.max_cards,
                  [(1, "1 個"), (2, "2 個"), (3, "3 個")])

        m.add_command(label=("編輯靜音名單…" if self.mute else "設定靜音名單…"),
                      command=self._mute_dialog)
        if self.mute:
            m.add_command(label="清空靜音名單", command=lambda: self._set_mute([]))
        m.add_separator()
        m.add_command(label="分享今天金句（存一張圖）", command=self.share_card)
        m.add_command(label="匯出今日聊天紀錄（.txt）", command=self.export_record)
        try:
            m.tk_popup(widget.winfo_pointerx(), widget.winfo_pointery())
        finally:
            m.grab_release()

    def _set_limit(self, n):
        self.limit = max(6, min(200, int(n)))
        self._save_last()
        self.set_text("cfg", self._cfg_text())
        self._reload_personas()

    def _set_mute(self, val):
        self.mute = [str(x).strip() for x in val if str(x).strip()][:60]
        self._save_last()
        self.set_text("cfg", self._cfg_text())
        self._reload_personas()

    def _reload_personas(self):
        """改人數／靜音之後，原地重掃一次（重用舊角色，唔重抽圖示）"""
        if not self.folder or not os.path.isdir(self.folder) or self._scan_busy:
            return
        old = list(self.personas)
        path, limit, mute = self.folder, self.limit, self.mute
        self._scan_busy = True
        self.set_text("sub", "正在按新設定重掃…")
        self._bg(lambda: scan_folder(path, self.rnd, limit=limit, mute=mute, keep=old),
                 self._on_reloaded)

    def _on_reloaded(self, ps):
        self._scan_busy = False
        if not ps:
            self.set_text("sub", "這個資料夾沒有東西可讀")
            return
        self.refresh_icons(quiet=True)
        self._start_with(ps)

    def _mute_dialog(self):
        top = tk.Toplevel(self.root)
        top.title("靜音名單 · 圖標脫口秀")
        top.configure(bg=UI_BG)
        try:
            top.transient(self.root)
            top.attributes("-topmost", True)
            top.iconphoto(True, getattr(self, "_icon_img", None) or "")
        except Exception:
            pass
        w, h = S(320), S(230)
        top.geometry("%dx%d+%d+%d" % (w, h, self.root.winfo_x() + S(24),
                                      self.root.winfo_y() + S(50)))
        top.resizable(False, False)
        tk.Label(top, text="不想被唸到的檔名關鍵字，一行一個（例：薪資、辭職、病歷）",
                 bg=UI_BG, fg=UI_MUT, justify="left", wraplength=S(300),
                 font=("Microsoft YaHei UI", -S(7))).pack(anchor="w", padx=S(10), pady=(S(10), S(4)))
        txt = tk.Text(top, bg=UI_CARD, fg=UI_TXT, insertbackground=UI_TXT, bd=0,
                      relief="flat", highlightthickness=1, highlightbackground=UI_LINE,
                      font=("Microsoft YaHei UI", -S(8)), padx=S(6), pady=S(4))
        txt.pack(fill="both", expand=True, padx=S(10))
        txt.insert("1.0", "\n".join(self.mute))

        def save():
            val = [ln.strip() for ln in txt.get("1.0", "end").splitlines() if ln.strip()]
            try:
                top.destroy()
            except Exception:
                pass
            self._set_mute(val)

        bar = tk.Frame(top, bg=UI_BG)
        bar.pack(fill="x", padx=S(10), pady=S(10))

        def mk(label, cmd, primary=False):
            b = tk.Button(bar, text=label, command=cmd, bd=0, relief="flat",
                          bg=(GREEN if primary else UI_CARD_HI),
                          fg=(UI_WHITE if primary else UI_BTN_FG),
                          activebackground=(GREEN_DK if primary else UI_LINE),
                          activeforeground=(UI_WHITE if primary else UI_BTN_FG),
                          font=("Microsoft YaHei UI", -S(8)), padx=S(10), pady=S(3),
                          cursor="hand2")
            b.pack(side="right", padx=(S(6), 0))
            return b

        mk("儲存", save, True)
        mk("取消", top.destroy)
        try:
            top.grab_set()
        except Exception:
            pass

    # ---------- 分享卡 ----------
    def share_card(self):
        p, text = None, ""
        if self.golden:
            _score, p, text = self.golden
        if p is None and self.personas:
            p = self.personas[0]
            text = "我喺呢個資料夾住咗好耐，今日終於有人開聲。"
        if p is None:
            self.set_text("sub", "先開始聊天，才有金句可以分享")
            return
        stamp = time.strftime("%Y%m%d_%H%M%S")
        out = ""
        for base in (APP_DIR, os.path.join(os.path.expanduser("~"), "Pictures")):
            try:
                path = os.path.join(base, "分享卡_%s.png" % stamp)
                make_share_card(p, text, path)
                out = path
                break
            except Exception:
                log_error(traceback.format_exc())
        if not out:
            self.set_text("sub", "分享卡寫入失敗，請看 錯誤.log")
            return
        self.set_text("sub", "分享卡已存到：%s" % os.path.basename(out))
        try:
            os.startfile(out)
        except Exception:
            pass

    # ---------- 托盤／右鍵氣泡／匯出紀錄 ----------
    def _hide_to_tray(self):
        self.root.withdraw()
        if not self.cfg.get("trayhint"):
            self.cfg["trayhint"] = 1
            self._save_last()
            self.tray.balloon("圖標脫口秀", "已縮到系統托盤，聊天繼續；雙擊托盤圖標返回面板")

    def _tray_event(self, arg):
        ev, x, y = arg
        if ev == "show":
            self.root.deiconify()
            self.root.lift()
            try:
                ctypes.windll.user32.SetForegroundWindow(self.root.winfo_id())
            except Exception:
                pass
            return
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="顯示面板", command=lambda: self._tray_event(("show", 0, 0)))
        m.add_command(label=("繼續" if self.paused else "暫停"), command=self.toggle_pause)
        m.add_command(label="更換資料夾", command=self._tray_choose)
        m.add_separator()
        m.add_command(label="結束", command=self._request_quit)
        try:
            m.tk_popup(x, y)
        finally:
            m.grab_release()

    def _tray_choose(self):
        self._tray_event(("show", 0, 0))
        self.choose_folder()

    def _on_card_menu(self, b, x, y):
        p = getattr(b, "who", None)
        if p is None:
            return
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="複製這句話", command=lambda: self._copy_line(b))
        m.add_command(label="靜音這個圖標", command=lambda: self._mute_persona(b))
        try:
            m.tk_popup(x, y)
        finally:
            m.grab_release()

    def _copy_line(self, b):
        text = getattr(b, "text", "")
        if not text:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.set_text("sub", "已複製到剪貼簿")
        except Exception:
            log_error(traceback.format_exc())

    def _mute_persona(self, b):
        p = getattr(b, "who", None)
        if p is None:
            return
        if p.name not in self.mute:
            self._set_mute(self.mute + [p.name])
        b.close()

    def export_record(self):
        if not self.record:
            self.set_text("sub", "今日未開聊，沒有紀錄可匯出")
            return
        stamp = time.strftime("%Y%m%d_%H%M%S")
        head = ["圖標脫口秀 · 聊天紀錄",
                "日期：%s" % time.strftime("%Y-%m-%d %H:%M"),
                "資料夾：%s" % (self.folder or "示範名單"),
                "成員：%d 位 · 共 %d 句" % (len(self.personas), len(self.record)),
                ""]
        body = ["%s  %s · %s：%s" % (time.strftime("%H:%M", time.localtime(ts)),
                                     p.short, p.role, txt)
                for ts, p, txt in self.record]
        out = ""
        for base in (APP_DIR, os.path.join(os.path.expanduser("~"), "Pictures")):
            try:
                path = os.path.join(base, "聊天紀錄_%s.txt" % stamp)
                with open(path, "w", encoding="utf-8") as f:
                    f.write("\n".join(head + body))
                out = path
                break
            except Exception:
                log_error(traceback.format_exc())
        if not out:
            self.set_text("sub", "紀錄寫入失敗，請看 錯誤.log")
            return
        self.set_text("sub", "紀錄已存到：%s" % os.path.basename(out))
        try:
            os.startfile(out)
        except Exception:
            pass

    def _lang_label(self, key=None):
        return dict(lang_list()).get(key or self.lang, "混合")

    def _set_lang(self, key, silent=False):
        global FORCE_LANG
        if key not in dict(lang_list()):
            key = "mix"
        self.lang = key
        FORCE_LANG = key
        for i, p in enumerate(getattr(self, "personas", [])):
            if key == "mix":
                p.set_lang("hk" if i % 2 == 0 else "cn")
            else:
                p.set_lang(key)
        self.recent = {}
        self.queue_lines = []
        for c in list(self.cards):
            try:
                c.close()
            except Exception:
                pass
        self.cards = []
        self._save_last()
        try:
            self.set_text("lang", "語言：%s" % self._lang_label())
            if not silent:
                self.set_text("sub", "已轉語言：%s" % self._lang_label())
        except Exception:
            pass

    def _lang_menu(self, widget):
        m = tk.Menu(widget, tearoff=0)
        var = tk.StringVar(value=self.lang)
        for key, label in lang_list():
            m.add_radiobutton(label=label, value=key, variable=var,
                              command=lambda k=key: self._set_lang(k))
        try:
            m.tk_popup(widget.winfo_pointerx(), widget.winfo_pointery())
        finally:
            m.grab_release()

    def _theme_label(self, key=None):
        return dict(theme_list()).get(key or self.theme, "通用")

    def _set_theme(self, key, silent=False):
        self.theme = key
        self.corpus = build_corpus(None if key == "all" else key)
        self.recent = {}
        self.queue_lines = []
        for c in list(self.cards):
            try:
                c.close()
            except Exception:
                pass
        self.cards = []
        self._save_last()
        try:
            self.set_text("theme", "主題：%s" % self._theme_label())
            if not silent:
                self.set_text("sub", "已轉主題：%s" % self._theme_label())
        except Exception:
            pass

    def _theme_menu(self, widget):
        m = tk.Menu(widget, tearoff=0)
        var = tk.StringVar(value=self.theme)
        for key, label in theme_list():
            m.add_radiobutton(label=label, value=key, variable=var,
                              command=lambda k=key: self._set_theme(k))
        try:
            m.tk_popup(widget.winfo_pointerx(), widget.winfo_pointery())
        finally:
            m.grab_release()

    def _save_last(self):
        try:
            if not hasattr(self, "cfg"):
                self.cfg = {}
            self.cfg.update({"folder": self.folder, "theme": self.theme,
                             "lang": self.lang,
                             "mute": list(getattr(self, "mute", [])),
                             "limit": getattr(self, "limit", 40),
                             "hold": getattr(self, "hold", 7000),
                             "gap": getattr(self, "gap", 2200),
                             "cards": getattr(self, "max_cards", 3)})
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # --------------------------------------------------- 啟動流程
    def choose_folder(self, silent_if_cancel=False):
        p = filedialog.askdirectory(title="選一個資料夾，裡面的圖標會變成一群人")
        if not p:
            return
        self.folder = os.path.abspath(p)
        self._save_last()
        self.start_folder(p)

    def start_demo(self):
        self.folder = ""
        self.set_text("folder", "示範名單 · 不是你真實的檔案")
        rnd = random.Random(7)
        now = time.time()
        ps = []
        for name, days, size in DEMO:
            is_dir = not ("." in name)
            ps.append(Persona(name, "", is_dir, size, now - days * 86400, rnd))
        self._start_with(ps)

    def start_folder(self, path):
        self.set_text("folder", self._short_path(path))
        self.set_text("sub", "正在讀取圖標…")
        if not hasattr(self, "golden"):
            self.golden = None
        self._scan_busy = True
        limit, mute = self.limit, self.mute
        seed = self.rnd.random()

        def work():
            p = os.path.normpath(path).lower()
            is_desk = p.endswith("desktop") or p.endswith("桌面")
            if is_desk:
                rects = desktop_icons()
            else:
                rects = explorer_icons(path)
                if not rects:
                    try:
                        os.startfile(path)          # 叫醒／打開資料夾視窗
                    except Exception:
                        log_error(traceback.format_exc())
                    time.sleep(1.0)
                    _ensure_explorer(path)
                    time.sleep(0.3)
                    rects = explorer_icons(path)
            ps = scan_folder(path, random.Random(seed), limit=limit, mute=mute)
            return ps, rects

        self._bg(work, self._on_folder_scanned)

    def _on_folder_scanned(self, res):
        self._scan_busy = False
        if not res:
            self.set_text("sub", "這個資料夾沒有東西可讀")
            return
        ps, rects = res
        self.icon_map = rects or {}
        if not ps:
            self.set_text("sub", "這個資料夾沒有東西可讀")
            return
        self.set_text("sub", "已對準 %d 個圖標" % max(0, len(self.icon_map) - 1))
        self._start_with(ps)

    def refresh_icons(self, delay=0, quiet=False):
        """背景掃一次真實圖示位置；靜默模式唔改提示文字（週期刷新用）"""
        def work():
            return icon_rects(self.folder) if self.folder else desktop_icons()

        def done(res):
            self.icon_map = res or {}
            if not quiet:
                self.set_text("sub", "已對準 %d 個圖標" % max(0, len(self.icon_map) - 1))

        def go():
            self._bg(work, done)

        if delay:
            self.root.after(delay, go)
        else:
            go()

    def _rescan_quiet(self):
        """週期性睇資料夾有無新檔／刪檔；只補新角色，唔重抽舊圖示"""
        if self._scan_busy or not self.folder:
            return
        self._scan_busy = True
        path, limit, mute = self.folder, self.limit, self.mute
        self._bg(lambda: scan_names(path, limit=limit, mute=mute), self._on_rescan)

    def _on_rescan(self, res):
        self._scan_busy = False
        if not res or not self.personas:
            return
        names, info = res
        if not names:
            return
        have = {p.name: p for p in self.personas}
        nameset = set(names)
        gone = [p for p in self.personas if p.name not in nameset
                and p.path and os.path.isdir(self.folder)]
        fresh = [n for n in names
                 if n not in have or getattr(have[n], "_stamp", None) != info.get(n)]
        if not fresh and not gone:
            return
        merged = []
        added = []
        for n in names:
            old = have.get(n)
            if old is not None and getattr(old, "_stamp", None) == info.get(n):
                merged.append(old)
                continue
            try:
                full = os.path.join(self.folder, n)
                size, mtime = info.get(n, (0, 0))
                p = Persona(n, full, os.path.isdir(full), size, mtime, self.rnd)
                p._stamp = (size, mtime)
                if FORCE_LANG in ("hk", "cn"):
                    p.set_lang(FORCE_LANG)
                merged.append(p)
                added.append(p)
            except Exception:
                log_error(traceback.format_exc())
        if len(merged) < 3:
            return
        if FORCE_LANG == "mix":
            if not any(p.lang == "hk" for p in merged):
                merged[0].lang = "hk"
            if not any(p.lang == "cn" for p in merged):
                merged[-1].lang = "cn"
        self.personas = merged
        self.queue_lines = []
        hello = "大家好，我係今日先搬入嚟嘅 %s，以後多多指教。"
        bye = "咦，%s 唔見咗喎，係咪執包袱走咗？"
        if added:
            p = added[0]
            t = hello % p.short if p.lang == "hk" else "大家好，我是今天刚搬进来的 %s，以后多多指教。" % p.short
            self.queue_lines.insert(0, (p, t))
        elif gone:
            p = merged[0]
            t = bye % gone[0].short if p.lang == "hk" else "咦，%s 不见了，是不是收拾东西走了？" % gone[0].short
            self.queue_lines.insert(0, (p, t))
        self.set_text("stat", "%d 位成員 · 已聊 %d 句" % (len(self.personas), self.beats))

    def reanchor(self):
        for c in self.cards:
            c.close()
        self.cards = []
        self.refresh_icons()
        if not self.icon_map:
            self.set_text("sub", "找不到圖標位置，會先彈在右下角")
        else:
            self.set_text("sub", "已重新對準 %d 個圖標" % max(0, len(self.icon_map) - 1))

    def _start_with(self, ps):
        for c in self.cards:
            c.close()
        self.cards = []
        self.queue_lines = []
        self.recent = {}
        self.last_speaker = None
        self.beats = 0
        self.personas = ps
        # 混合模式先要兩邊語言都有
        if len(ps) >= 2 and FORCE_LANG == "mix":
            if not any(p.lang == "hk" for p in ps):
                ps[0].lang = "hk"
            if not any(p.lang == "cn" for p in ps):
                ps[-1].lang = "cn"
        self.set_text("stat", "%d 位成員 · 準備開聊" % len(ps))
        if not self.cfg.get("hint"):
            self.set_text("sub", "提示：氣泡貼在圖標原位旁邊，幾秒後消失；按 ESC 結束")
            self._tip_until = time.time() + 14
            self._pending_sub = "他們開始自己聊天…"
            self.root.after(14000, self._end_tip)
            self.cfg["hint"] = 1
            self._save_last()
        else:
            self.set_text("sub", "他們開始自己聊天…")
        self.root.after(400, self._beat)

    def _short_path(self, p):
        return short_path(p)

    # --------------------------------------------------- 傾偈
        # ------------------------------------------------- 節拍
    def _beat(self):
        if self.quitting or self.paused:
            return
        if not self.personas:
            return
        gap = int(self.rnd.uniform(self.gap * 0.68, self.gap * 1.32))
        try:
            if not self.queue_lines:
                self.queue_lines = self._build_round()
            p, text = self.queue_lines.pop(0)
            self._show(p, text)
            self.beats += 1
            self.set_text("stat", "%d 位成員 · 已聊 %d 句" % (len(self.personas), self.beats))
            # 同一人連講（小劇場）就加快，似真係一輪嘴講落去
            if self.queue_lines and self.queue_lines[0][0] is p:
                gap = int(self.rnd.uniform(self.gap * 0.43, self.gap * 0.75))
        except Exception:
            log_error(traceback.format_exc())
        self.after_id = self.root.after(gap, self._beat)

    def _pick(self, avoid=None):
        ps = self.personas
        if len(ps) == 1:
            return ps[0]
        pool = ps
        last = self.last_speaker
        if last is not None and self.rnd.random() < 0.6:
            other = [p for p in ps if p.lang != last.lang]
            if other:
                pool = other
        p = self.rnd.choice(pool)
        for _ in range(8):
            if p.name != (avoid or "") and p.name != (last.name if last else ""):
                break
            p = self.rnd.choice(pool)
        return p

    def _bonus_bank(self):
        """時段彩蛋：12 月混年末、週五／深夜混趕工、5–6 月混考試；介面不顯示"""
        now = time.localtime()
        keys = []
        if now.tm_mon == 12:
            keys.append("yearend")
        if now.tm_wday == 4 or now.tm_hour >= 22 or now.tm_hour < 6:
            keys.append("crunch")
        if now.tm_mon in (5, 6):
            keys.append("exam")
        if not keys:
            return None
        out = {}
        for lang in ("hk", "cn"):
            d = {}
            for k in keys:
                for tag, lines in THEMES[k][lang].items():
                    d.setdefault(tag, []).extend(lines)
            out[lang] = d
        return out

    def _line(self, p, tag, other=None):
        bank = self.corpus.get(p.lang, self.corpus["hk"])
        bonus = self._bonus_bank()
        if bonus and self.rnd.random() < 0.18:
            bb = bonus.get(p.lang) or {}
            if bb.get(tag):
                bank = bb
        text = ""
        for _ in range(5):
            text = pick_line(self.rnd, bank, tag, self.recent, time.time(), lang=p.lang)
            if "{dim}" in text and not p.dim:
                continue
            if "{items}" in text and not p.items:
                continue
            break
        if len(self.recent) > 4000:
            cutoff = time.time() - COOLDOWN - 60
            self.recent = {k: v for k, v in self.recent.items() if v > cutoff}
        return self._fill(text, p, other)

    def _fill(self, text, p, other=None):
        return (text.replace("{count}", str(p.count))
                    .replace("{freq}", p.freq)
                    .replace("{since}", p.since)
                    .replace("{size}", p.size_txt or "細細粒")
                    .replace("{ext}", (p.ext or "FILE").upper())
                    .replace("{role}", p.role)
                    .replace("{name}", p.short)
                    .replace("{other}", other or p.short)
                    .replace("{items}", p.items or "一大堆")
                    .replace("{dim}", p.dim or "唔知幾大")
                    .replace("{last}", p.last_txt)
                    .replace("{changed}", p.changed_txt)
                    .replace("{made}", p.made_txt)
                    .replace("{half}", str(int(p.count / 2))))

    def _build_round(self):
        out = []
        if len(self.personas) >= 3 and self.rnd.random() < 0.45:
            return self._build_scene()
        arc = list(self.rnd.choice(ARCS))
        if self.beats < 2:
            arc = ["open", "qa"] + arc[:2]
        # 星期一：劇本中間插一個 deadline 位
        if time.localtime().tm_wday == 0 and "deadline" not in arc and len(arc) > 3:
            i = self.rnd.randrange(1, len(arc) - 1)
            if arc[i] != "qa":
                arc[i] = "deadline"
        prev = None
        for tag in arc:
            if tag == "qa":
                p = self._pick(avoid=prev.name if prev else None)
                out.append((p, self._line(p, "ask")))
                p2 = self._pick(avoid=p.name)
                out.append((p2, self._line(p2, "answer", other=p.short)))
                self.last_speaker = p2
                prev = p2
                continue
            p = self._pick(avoid=prev.name if prev else None)
            if self.custom and self.rnd.random() < 0.15:
                text = pick_line(self.rnd, {"custom": self.custom}, "custom",
                                 self.recent, time.time(), lang=p.lang)
                out.append((p, self._fill(text, p)))
            else:
                out.append((p, self._line(p, tag)))
            self.last_speaker = p
            prev = p
        return out

    def _build_scene(self):
        """小劇場：同一位嘉賓連講三句，另一位插一句，再由本人收尾"""
        out = []
        p = self._pick(avoid=self.last_speaker.name if self.last_speaker else None)
        for t in ("open", self.rnd.choice(["usage", "age", "content", "flex"]), "banter"):
            out.append((p, self._line(p, t)))
        q = self._pick(avoid=p.name)
        out.append((q, self._line(q, self.rnd.choice(["banter", "quote", "nonsense"]),
                                  other=p.short)))
        out.append((p, self._line(p, "close")))
        self.last_speaker = p
        return out

    def _rect_for(self, p):
        m = self.icon_map or {}
        for key in (p.name, p.short, os.path.splitext(p.name)[0]):
            if key in m:
                return m[key]
        low = (p.short or "").lower()
        for k, v in m.items():
            kl = k.lower()
            if low and (low == kl or low in kl or kl.startswith(low + ".")):
                return v
        return None

    def _note_golden(self, p, text):
        """記住今日最適合做分享卡嘅一句（長短適中、有語氣）"""
        n = len(text)
        if n < 8 or n > 48:
            return
        score = 40 - abs(n - 28)
        if "？" in text or "?" in text:
            score += 6
        if text.count("，") >= 2:
            score += 4
        if self.golden is None or score > self.golden[0]:
            self.golden = (score, p, text)

    def _show(self, p, text):
        w, h = card_size(p, text)
        life = int(self.rnd.uniform(self.hold * 0.8, self.hold * 1.25))
        rect = self._rect_for(p)
        if rect:
            ix, iy, iw, ih = rect
            x0, y0, x1, y1 = work_area_at(ix + iw // 2, iy + ih // 2)
        else:
            ix = iy = iw = ih = 0
            x0, y0, x1, y1 = work_area()
        side = "left"
        icy = None
        if rect:
            icy = iy + ih // 2
            if ix + iw + w + S(6) <= x1 - S(4):
                x = ix + iw + S(6)
                side = "left"
            elif ix - w - S(6) >= x0 + S(4):
                x = ix - w - S(6)
                side = "right"
            else:
                x = max(x0 + S(4), min(ix + iw + S(4), x1 - w - S(4)))
                side = "left"
            y = int(icy - h // 2)
            y = max(y0 + S(4), min(y, y1 - h - S(4)))
            pos = (x, y)
        else:
            pos = self._free_spot(w, h, (x0, y0, x1, y1))
        pos = self._avoid_cards(pos, w, h, (x0, y0, x1, y1))
        tail_y = int(icy - pos[1]) if icy is not None else h // 2
        img, w2, h2 = render_card(p, text, side, tail_y)
        b = Bubble(self.root, img, w2, h2, pos[0], pos[1], life,
                   on_click=self._on_card_click, on_menu=self._on_card_menu)
        b.who = p
        b.side = side
        b.tail_y = tail_y
        b.text = text
        self.cards.append(b)
        self.record.append((time.time(), p, text))
        if len(self.record) > 3000:
            self.record = self.record[-3000:]
        self._note_golden(p, text)
        while len(self.cards) > self.max_cards:
            self.cards.pop(0).close()

    def _on_card_click(self, b):
        """點氣泡：同一位嘉賓即刻回你一句"""
        if self.quitting:
            return
        p = getattr(b, "who", None)
        if p is None:
            return
        tag = self.rnd.choice(["banter", "quote", "nonsense", "answer", "age", "usage"])
        text = self._line(p, tag)
        side = getattr(b, "side", "left")
        tail = getattr(b, "tail_y", 0)
        img, w2, h2 = render_card(p, text, side, tail)
        b.poke(img, w2, h2, int(self.rnd.uniform(self.hold * 0.75, self.hold * 1.1)))
        b.text = text
        self.record.append((time.time(), p, text))
        self._note_golden(p, text)

    def _avoid_cards(self, pos, w, h, area):
        x, y = pos
        x0, y0, x1, y1 = area
        for _ in range(10):
            hit = False
            for c in self.cards:
                if c.dead:
                    continue
                if x < c.x + c.w + S(6) and x + w + S(6) > c.x and \
                        y < c.y + c.h + S(6) and y + h + S(6) > c.y:
                    hit = True
                    break
            if not hit:
                return x, y
            y += h + S(8)
            if y + h > y1 - S(8):
                y = max(y0 + S(8), pos[1] - (h + S(8)))
                if y == pos[1]:
                    break
        return x, y

    def _free_spot(self, w, h, area=None):
        if area:
            x0, y0, x1, y1 = area
        else:
            x0, y0, x1, y1 = work_area()
        px, py = self.root.winfo_x(), self.root.winfo_y()
        pw, ph = self.panel_w, self.panel_h
        # 集中喺右下角一塊「聊天區」，唔好散到成個桌面
        left = max(x0 + S(20), x1 - S(980))
        right = x1 - S(48)
        top = max(y0 + S(120), y1 - S(760))
        bottom = y1 - S(140)
        best = None
        for _ in range(46):
            x = self.rnd.randint(left, max(left, right - w))
            y = self.rnd.randint(top, max(top, bottom - h))
            if x < px + pw and x + w > px and y < py + ph and y + h > py:
                continue
            ok = True
            for c in self.cards:
                if c.dead:
                    continue
                try:
                    cx, cy = c.win.winfo_x(), c.win.winfo_y()
                    cw, ch = c.w.w, c.h
                except Exception:
                    continue
                if x < cx + cw + S(8) and x + w + S(8) > cx and y < cy + ch + S(8) and y + h + S(8) > cy:
                    ok = False
                    break
            if ok:
                return x, y
            if best is None:
                best = (x, y)
        return best or (left, top)

    # --------------------------------------------------- 控制
    def toggle_pause(self):
        self.paused = not self.paused
        if self.paused:
            if self.after_id:
                self.root.after_cancel(self.after_id)
                self.after_id = None
            self.set_text("sub", "已暫停 · 再按「繼續」")
        else:
            self.set_text("sub", "繼續聊天…")
            self.after_id = self.root.after(600, self._beat)

    def _request_quit(self):
        self.quitting = True

    def _poll_quit(self):
        if self.quitting:
            self.quit()
            return
        if not self.root.winfo_exists():
            return
        self.root.after(120, self._poll_quit)

    def quit(self):
        if getattr(self, "_done", False):
            return
        self._done = True
        self.quitting = True
        self.paused = True
        try:
            if self.after_id:
                self.root.after_cancel(self.after_id)
                self.after_id = None
        except Exception:
            pass
        try:
            if self._tick_id:
                self.root.after_cancel(self._tick_id)
                self._tick_id = None
        except Exception:
            pass
        for c in list(self.cards):
            c.close()
        self.cards = []
        try:      # 正常拆掉全域鍵盤鉤，唔留殭屍鉤
            self.keys.stop()
        except Exception:
            log_error(traceback.format_exc())
        try:      # 移除托盤圖標，唔留殭屍 icon
            self.tray.stop()
        except Exception:
            log_error(traceback.format_exc())
        try:
            self.root.destroy()
        except Exception:
            pass
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        os._exit(0)

    def run(self):
        self.root.mainloop()


def scan_names(path, limit=42, mute=None):
    """只讀檔名／大小／時間，唔開圖唔抽圖示（可以放心擺喺背景執行緒）。
    回傳 (名單順序, {name: (size, mtime)})"""
    files = []
    folders = []
    try:
        for name in os.listdir(path):
            if mute and any(m and m.lower() in name.lower() for m in mute):
                continue
            full = os.path.join(path, name)
            try:
                st = os.stat(full)
            except Exception:
                continue
            if os.path.isdir(full):
                folders.append((name, full, st))
            else:
                files.append((name, full, st))
    except Exception:
        return [], {}

    files.sort(key=lambda t: -t[2].st_mtime)
    picked = files[:limit]
    picked += folders[:6]
    info = {n: (st.st_size, st.st_mtime) for n, _f, st in picked}
    return [n for n, _f, _s in picked], info


def scan_folder(path, rnd, limit=42, mute=None, keep=None):
    """建立角色；keep 係上一輪嘅 Persona（同名同大小同時間就重用，唔重複抽圖示）"""
    names, info = scan_names(path, limit=limit, mute=mute)
    old = {}
    for p in (keep or []):
        old[p.name] = p
    ps = []
    for name in names:
        full = os.path.join(path, name)
        size, mtime = info.get(name, (0, 0))
        prev = old.get(name)
        if prev is not None and getattr(prev, "_stamp", None) == (size, mtime):
            ps.append(prev)
            continue
        p = Persona(name, full, os.path.isdir(full), size, mtime, rnd)
        p._stamp = (size, mtime)
        ps.append(p)

    if len(ps) < 3:
        now = time.time()
        for nm in ("資源回收筒", "我的電腦", "下載"):
            if len(ps) >= 3:
                break
            ps.append(Persona(nm, "", True, 0, now - 900 * 86400, rnd))
    return ps


def main():
    # 單一實例：已有實例就把它的視窗叫上嚟，自己退出
    k = ctypes.windll.kernel32
    k.CreateMutexW.restype = wt.HANDLE
    mutex = k.CreateMutexW(None, False, "Local\\IconTalkShow_SingleInstance")
    if k.GetLastError() == 183:                     # ERROR_ALREADY_EXISTS
        u = ctypes.windll.user32
        tray = u.FindWindowW("IconTalkTrayWnd", None)
        if tray:                                    # 叫已有實例從托盤還原面板
            u.PostMessageW(tray, TrayIcon.WM_TRAY, 1, 0x0203)
        hw = u.FindWindowW(None, "圖標脫口秀")
        if hw:
            u.ShowWindow(hw, 9)                     # SW_RESTORE
            u.SetForegroundWindow(hw)
        return
    folder = ""
    for a in sys.argv[1:]:
        if a and not a.startswith("-"):
            folder = a
            break
    if folder:
        folder = os.path.abspath(folder)
        if os.path.isfile(folder):          # 拖一個檔案上嚟，就用佢所屬嘅資料夾
            folder = os.path.dirname(folder)
    app = App(folder)
    app.run()


if __name__ == "__main__":
    main()





