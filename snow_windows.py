"""Visible top-level windows, in front-to-back order. No window text is read."""
import os
import sys


def list_windows():
    """Return (id, left, top, right, bottom) in screen coordinates.

    These APIs are inherently best effort: OS compositors can hide secure,
    full-screen, minimized or special surfaces from enumeration.
    """
    if os.environ.get('QT_QPA_PLATFORM') == 'offscreen':
        return []
    if sys.platform == 'win32':
        return _windows()
    if sys.platform == 'darwin':
        return _mac()
    return []


def _windows():
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.IsIconic.argtypes = [wintypes.HWND]
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    result = []
    try:
        dwm = ctypes.windll.dwmapi
        dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    except Exception:
        dwm = None

    @callback_type
    def collect(hwnd, _):
        try:
            if not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd) or not u.GetWindowTextLengthW(hwnd):
                return True
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid():
                return True
            # Tool and child windows are usually menus/tooltips, not app windows.
            if u.GetWindowLongW(hwnd, -20) & 0x80 or u.GetWindowLongW(hwnd, -16) & 0x40000000:
                return True
            if dwm:
                cloaked = wintypes.DWORD()
                if dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0 and cloaked.value:
                    return True
            rect = wintypes.RECT()
            if dwm and dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) == 0:
                pass
            elif not u.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
            if rect.right-rect.left >= 100 and rect.bottom-rect.top >= 80:
                result.append((int(hwnd), rect.left, rect.top, rect.right, rect.bottom))
        except Exception:
            pass
        return True
    u.EnumWindows(collect, 0)
    return result[:40]


def _mac():
    import Quartz
    flags = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    info = Quartz.CGWindowListCopyWindowInfo(flags, Quartz.kCGNullWindowID) or []
    result = []
    for win in info:
        if win.get('kCGWindowOwnerPID') == os.getpid() or win.get('kCGWindowLayer', 0) != 0:
            continue
        if float(win.get('kCGWindowAlpha', 1)) < 0.5:
            continue
        b = win.get('kCGWindowBounds', {})
        x, y, w, h = (float(b.get(k, 0)) for k in ('X', 'Y', 'Width', 'Height'))
        if w >= 100 and h >= 80:
            result.append((int(win['kCGWindowNumber']), x, y, x+w, y+h))
    return result[:40]


def visible_shelves(windows, screen):
    """Clip tops to the screen and subtract rectangles belonging to windows in front."""
    sx, sy, sw, sh = screen
    result, occluders = [], []
    for ident, left, top, right, bottom in windows:
        x1, x2 = max(left, sx), min(right, sx + sw)
        if x1 < x2 and sy + 4 <= top < sy + sh:
            spans = [(x1, x2)]
            for ol, ot, or_, ob in occluders:
                # Snow rests above the edge, so obscure when the front window
                # intersects the strip in which the snow would be drawn.
                if ot <= top and ob > top - 18:
                    spans = [(a, min(b, ol)) for a,b in spans if a < ol] + [(max(a, or_), b) for a,b in spans if b > or_]
            spans = [(a-sx, b-sx) for a, b in spans if b-a >= 10]
            if spans:
                result.append((ident, top-sy, spans))
        occluders.append((left, top, right, bottom))
    return result
