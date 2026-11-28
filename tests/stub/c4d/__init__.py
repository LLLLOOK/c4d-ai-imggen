# -*- coding: utf-8 -*-
"""假 c4d 模块：只够 import 与注册调用不报错，供无头导入测试。"""
import sys
import types


class Vector:
    def __init__(self, *a):
        self.v = a


class BaseBitmap:
    def __init__(self):
        self._w = self._h = 1

    def Init(self, p):
        return 0

    def GetBw(self):
        return self._w

    def GetBh(self):
        return self._h


class _GuiBase:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, n):
        def f(*a, **k):
            return None
        return f


class GeUserArea(_GuiBase):
    def GetWidth(self):
        return 100

    def GetHeight(self):
        return 100


class GeDialog(_GuiBase):
    pass


class CommandData(_GuiBase):
    pass


mod = sys.modules[__name__]


def __getattr__(name):
    return 0


plugins = types.ModuleType("c4d.plugins")
plugins.CommandData = CommandData
plugins.RegisterCommandPlugin = lambda *a, **k: True
gui = types.ModuleType("c4d.gui")
gui.GeDialog = GeDialog
gui.GeUserArea = GeUserArea
gui.MessageDialog = lambda *a, **k: None
bitmaps = types.ModuleType("c4d.bitmaps")
bitmaps.BaseBitmap = BaseBitmap
storage = types.ModuleType("c4d.storage")
storage.LoadFile = lambda *a, **k: None
for _n, _m in (("plugins", plugins), ("gui", gui),
               ("bitmaps", bitmaps), ("storage", storage)):
    setattr(mod, _n, _m)
    sys.modules["c4d." + _n] = _m
mod.Vector = Vector
