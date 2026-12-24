"""WebView2 host for Tk on Windows x64. All COM calls run on Tk's STA."""

import ctypes as c
from ctypes.wintypes import RECT
from pathlib import Path
import os, uuid

P, I, W = c.c_void_p, c.c_long, c.c_wchar_p
F = c.WINFUNCTYPE


def check(hr):
    if hr < 0:
        raise OSError(f"WebView2 HRESULT 0x{hr & 0xFFFFFFFF:08X}")


def invoke(obj, index, types=(), *args):
    table = c.cast(obj, c.POINTER(c.POINTER(P))).contents
    check(F(I, P, *types)(table[index])(obj, *args))


class Callback:
    def __init__(self, fn, interface="49511172-cc67-4bca-9923-137112f4c4cc"):
        accepted = {
            uuid.UUID(i).bytes_le
            for i in [interface, "00000000-0000-0000-c000-000000000046"]
        }
        self.refs = 1

        def query(this, iid, out):
            if c.string_at(iid, 16) not in accepted:
                out[0] = None
                return -2147467262
            out[0] = this
            ref(this)
            return 0

        def ref(this):
            self.refs += 1
            return self.refs

        def release(this):
            self.refs -= 1
            return self.refs

        self.functions = (
            F(I, P, P, c.POINTER(P))(query),
            F(I, P)(ref),
            F(I, P)(release),
            F(I, P, I, P)(fn),
        )
        self.table = (P * 4)(*(c.cast(f, P) for f in self.functions))
        self.ptr = c.pointer(c.cast(self.table, P))


class View:
    def __init__(self, frame, status, url):
        self.hwnd = frame.winfo_id()
        self.url = url
        self.error = None

        def poll():
            if self.error:
                status.set(self.error)
            elif not self.closed and not self.core:
                frame.after(120, poll)

        frame.after(120, poll)
        self.controller = self.core = None
        self.closed = False
        check(c.windll.ole32.CoInitializeEx(None, 2))
        self.loader = c.WinDLL(str(Path(__file__).with_name("WebView2Loader.dll")))
        create = self.loader.CreateCoreWebView2EnvironmentWithOptions
        create.argtypes = (W, W, P, P)
        self.env_cb = Callback(self.environment, "4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d")
        self.ctrl_cb = Callback(self.ready, "6c4819f3-c9b7-4260-8127-c9f5bde7f68c")
        frame.bind("<Configure>", self.resize)
        profile = os.path.join(os.environ["LOCALAPPDATA"], "LCSC-Altium", "CAD")
        check(create(None, profile, None, self.env_cb.ptr))

    def environment(self, this, hr, env):
        try:
            check(hr)
            if not self.closed:
                invoke(env, 3, (P, P), self.hwnd, self.ctrl_cb.ptr)
        except Exception as exc:
            self.error = str(exc)
        return 0

    def ready(self, this, hr, ctrl):
        try:
            check(hr)
            if self.closed:
                return 0
            invoke(ctrl, 1)
            self.controller = ctrl
            self.core = P()
            invoke(ctrl, 25, (c.POINTER(P),), c.byref(self.core))
            self.resize()
            invoke(ctrl, 4, (I,), 1)
            self.navigate(self.url)
        except Exception as exc:
            self.error = str(exc)
        return 0

    def navigate(self, url):
        self.url = url
        if self.core:
            invoke(self.core, 5, (W,), url)

    def resize(self, event=None):
        if self.controller:
            rect = RECT()
            c.windll.user32.GetClientRect(P(self.hwnd), c.byref(rect))
            invoke(self.controller, 6, (RECT,), rect)
            invoke(self.controller, 23)

    def close(self):
        self.closed = True
        if self.controller:
            invoke(self.controller, 24)
            if self.core:
                invoke(self.core, 2)
            invoke(self.controller, 2)
            self.controller = self.core = None
        c.windll.ole32.CoUninitialize()
