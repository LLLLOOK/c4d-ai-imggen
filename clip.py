# -*- coding: utf-8 -*-
"""Windows 剪贴板取图 / 多选文件对话框 / 光标屏幕坐标（ctypes 那套）。不 import c4d。"""
import os
import ctypes
import struct
from ctypes import wintypes


def get_open_filenames(title="选择参考图（可按住 Ctrl 多选）"):
    """弹 Windows 多选图片框，返回路径列表；取消或失败返回 None。"""
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    OFN_ALLOWMULTISELECT = 0x00000200
    OFN_EXPLORER = 0x00080000
    OFN_FILEMUSTEXIST = 0x00001000

    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD),
            ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE),
            ("lpstrFilter", wintypes.LPCWSTR),
            ("lpstrCustomFilter", wintypes.LPWSTR),
            ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD),
            ("lpstrFile", wintypes.LPWSTR),
            ("nMaxFile", wintypes.DWORD),
            ("lpstrFileTitle", wintypes.LPWSTR),
            ("nMaxFileTitle", wintypes.DWORD),
            ("lpstrInitialDir", wintypes.LPCWSTR),
            ("lpstrTitle", wintypes.LPCWSTR),
            ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD),
            ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", wintypes.LPCWSTR),
            ("lCustData", wintypes.LPARAM),
            ("lpfnHook", wintypes.LPVOID),
            ("lpTemplateName", wintypes.LPCWSTR),
        ]

    buf = ctypes.create_unicode_buffer(65536)
    flt = ctypes.create_unicode_buffer(
        "图片\0*.png;*.jpg;*.jpeg;*.webp;*.bmp\0所有文件\0*.*\0\0")
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.lpstrFilter = ctypes.cast(flt, wintypes.LPCWSTR)
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrTitle = title
    ofn.Flags = OFN_EXPLORER | OFN_ALLOWMULTISELECT | OFN_FILEMUSTEXIST
    if not windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        try:
            globals()["last_err"] = windll.comdlg32.CommDlgExtendedError()
        except Exception:
            globals()["last_err"] = "?"
        return None
    items = [s for s in "".join(buf[:]).split("\0") if s]
    if not items:
        return None
    if len(items) == 1:
        return [items[0]]
    return [os.path.join(items[0], n) for n in items[1:]]


def _grab_clip_bytes(fmt):
    """取剪贴板指定格式的原始字节（任意 handle 型格式）；无则 None。"""
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    user32 = windll.user32
    kernel32 = windll.kernel32
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not user32.OpenClipboard(0):
        return None
    try:
        h = user32.GetClipboardData(fmt)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        if not p:
            return None
        try:
            size = kernel32.GlobalSize(h)
            data = ctypes.string_at(p, size)
        finally:
            try:
                kernel32.GlobalUnlock(h)
            except Exception:
                pass
        return data
    finally:
        user32.CloseClipboard()


def _dib_to_bmp(dib):
    """把未压缩 DIB（BITMAPINFOHEADER / V4 / V5 头）包成合法 BMP 文件字节。

    r326 修像素起点（体检报告 A7）：以前一律 `14 + 头长 + (12 if 位域)`，两处错——
    ① **BI_BITFIELDS 那 12 字节掩码只在 40 字节的旧头之后**；BITMAPV4HEADER(108) /
      V5HEADER(124) 自己就把掩码装在头里，再加 12 就凭空多出 12 字节，
      写出去的文件 `bfOffBits` 骗人 → 从 PS / 部分截图工具粘的图整条错位、偏色。
    ② **带调色板的 DIB（8/4/1 位）从没算过调色板**，起点少算了 `表项数 × 4` 字节 → 花图。
    算不出可信起点就返回 None（并写 `last_err`），调用方会改试原始 PNG/JPEG 那两路，
    而不是存一份自己宣称是 BMP、实际对不上号的字节。
    """
    globals()["last_err"] = ""
    if not dib or len(dib) < 40:
        globals()["last_err"] = "DIB 太短(%d 字节，头就要 40)" % len(dib or b"")
        return None
    hdr_size = struct.unpack_from("<I", dib, 0)[0]
    if hdr_size < 40:      # BITMAPCOREHEADER(12) 那套老格式：位深/平面在别的位置，不支持
        globals()["last_err"] = "不支持的 DIB 头长 %d（只要 BITMAPINFOHEADER 及以上）" % hdr_size
        return None
    w, h = struct.unpack_from("<ii", dib, 4)
    # ⚠ 偏移是**相对 DIB 本身**（没有 14 字节文件头）：biBitCount@14、biCompression@16、
    # biSizeImage@20、biClrUsed@32。别照 `bmp_to_png` 里那套 28/16 抄 —— 那个函数的 `data`
    # 是**完整 BMP**，偏移整体 +14。（第一版就抄错了，`tests/test_clip_dib.py` 当场报红。）
    bpp = struct.unpack_from("<H", dib, 14)[0]
    comp = struct.unpack_from("<I", dib, 16)[0]
    size_image = struct.unpack_from("<I", dib, 20)[0]
    clr_used = struct.unpack_from("<I", dib, 32)[0]
    if comp not in (0, 3):        # 只认 BI_RGB / BI_BITFIELDS（RLE/JPEG/PNG 内嵌都不接）
        globals()["last_err"] = "DIB 压缩方式 %d 不认" % comp
        return None
    if w <= 0 or h == 0:
        globals()["last_err"] = "DIB 尺寸异常 %dx%d" % (w, h)
        return None
    # 掩码：只有 40 字节旧头才需要额外 12 字节；V4(108)/V5(124) 已含在头里
    extra = 12 if (comp == 3 and hdr_size == 40) else 0
    # 调色板：只有 <=8 位才有；项数优先信 biClrUsed，为 0 才是"满表"
    pal = 0
    if bpp in (1, 4, 8):
        n = clr_used if clr_used else (1 << bpp)
        pal = n * 4
    pixel_off = 14 + hdr_size + extra + pal
    # ⚠ 比长度时用的是**像素在 DIB 内的起点**（不含那 14 字节文件头）——
    # 写成 `pixel_off + …` 会凭空多算 14 字节，把正常尺寸的 DIB 判成"像素不够"而拒收
    # （第一版就踩了这个，靠 `tests/test_clip_dib.py` 抓出来的）。
    dib_pix_start = hdr_size + extra + pal
    stride = ((w * bpp + 31) // 32) * 4
    need = dib_pix_start + stride * abs(h)
    if size_image:
        need = max(need, dib_pix_start + size_image)
    if need > len(dib):
        globals()["last_err"] = ("DIB 像素数据不够：DIB 内像素起点%d + 每行%d × %d 行 = %d 字节，"
                                 "实际只有 %d 字节" % (dib_pix_start, stride, abs(h),
                                                      need, len(dib)))
        return None
    file_hdr = struct.pack("<2sIHHI", b"BM", 14 + len(dib), 0, 0, pixel_off)
    return file_hdr + dib


def _png_chunk(tag, payload):
    import zlib
    body = tag + payload
    return (struct.pack(">I", len(payload)) + body
            + struct.pack(">I", zlib.crc32(body) & 0xffffffff))


def bmp_to_png(data):
    """把未压缩 BMP 转成真 PNG（无损，体积小好几倍）。剪贴板走 CF_DIB 时拿到的是 BMP，
    实测一张产品截图就有 3.09MB，原样上传白扔几秒带宽——r249 起先转 PNG 再存。

    只认 24/32 位的 BI_RGB / BI_BITFIELDS；**任何不认或异常都返回 None**，
    调用方拿到 None 就照旧存原字节，绝不让转换失败拖垮粘图这条主路径。
    32 位那路强制 alpha=255：剪贴板 DIB 的第 4 字节通常是 0，照搬会得到一张全透明的图。
    """
    import zlib
    try:
        if not data or data[:2] != b"BM" or len(data) < 54:
            return None
        pix_off = struct.unpack_from("<I", data, 10)[0]
        hdr = struct.unpack_from("<I", data, 14)[0]
        if hdr < 40:
            return None
        w, h = struct.unpack_from("<ii", data, 18)
        bpp, comp = struct.unpack_from("<HI", data, 28)
        if comp not in (0, 3) or bpp not in (24, 32) or w <= 0 or h == 0:
            return None
        top_down = h < 0
        h = abs(h)
        stride = ((w * bpp + 31) // 32) * 4
        need = pix_off + stride * h
        if need > len(data):
            return None
        src = data[pix_off:need]
        ch = 4 if bpp == 32 else 3
        rows = []
        for sy in range(h):
            line = bytearray(src[sy * stride:sy * stride + w * ch])
            if len(line) != w * ch:
                return None
            # BMP 存 BGR(A)，PNG 存 RGB(A)——扩展切片赋值是 C 速度，别写成逐像素循环
            if ch == 4:
                line[0::4], line[2::4] = line[2::4], line[0::4]
                line[3::4] = b"\xff" * w
            else:
                line[0::3], line[2::3] = line[2::3], line[0::3]
            rows.append(bytes(line))
        if not top_down:          # BMP 默认自下而上，PNG 恒自上而下
            rows.reverse()
        raw = b"".join(b"\x00" + r for r in rows)
        idat = zlib.compress(raw, 6)
        ihdr = struct.pack(">IIBBBBB", w, h, 8, 6 if ch == 4 else 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr)
                + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b""))
    except Exception:
        return None


def clipboard_image_bytes():
    """剪贴板有位图则返回图片文件字节（BMP 或原始 PNG/JPEG），否则 None。
    优先 CF_DIB / CF_DIBV5；再退到注册的原始 "PNG"/"JPG"/"JPEG"（微信/Snipaste/部分浏览器）。
    r326：剪贴板里**确实有** CF_DIB 但 `_dib_to_bmp` 拒收（截断/压缩方式不认）时，
    把原因留在 `last_err` 里 —— 以前这种情况和"剪贴板根本没有图"完全同形，
    状态栏只会说"剪贴板里没有可粘贴的图"，而它说的是假话。"""
    globals()["last_err"] = ""
    dib_seen = ""
    for fmt in (8, 17):          # CF_DIB, CF_DIBV5（标准 id 是 17，不是 122）
        raw = _grab_clip_bytes(fmt)
        if not raw:
            continue
        bmp = _dib_to_bmp(raw)
        if bmp:
            return bmp
        dib_seen = "CF_DIB %d 字节，%s" % (len(raw), globals().get("last_err") or "打包失败")
    windll = getattr(ctypes, "windll", None)
    if windll is not None:
        # RegisterClipboardFormatW 是宽字符 API，必须声明 argtypes，否则 str 被当 UTF-8 char* 传入
        windll.user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
        for nm in ("PNG", "JPG", "JPEG"):
            rid = windll.user32.RegisterClipboardFormatW(nm)
            if not rid:
                continue
            raw = _grab_clip_bytes(rid)
            if raw and len(raw) > 8:
                return raw       # 原始 PNG/JPEG 字节，InitWith 按内容嗅探
    if dib_seen:
        globals()["last_err"] = dib_seen
    return None


def clipboard_file_paths(exts=(".png", ".jpg", ".jpeg", ".webp", ".bmp",
                               ".tif", ".tiff", ".gif")):
    """剪贴板里若是「复制的文件」(CF_HDROP)，返回其中的图片路径列表；否则 None。
    覆盖资源管理器里 Ctrl+C 一个/多个图片文件后粘贴的场景。"""
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    user32 = windll.user32
    shell32 = windll.shell32
    CF_HDROP = 15
    user32.GetClipboardData.restype = ctypes.c_void_p
    qf = shell32.DragQueryFileW
    qf.argtypes = [ctypes.c_void_p, ctypes.c_uint, wintypes.LPWSTR, ctypes.c_uint]
    qf.restype = ctypes.c_uint
    if not user32.OpenClipboard(0):
        return None
    try:
        h = user32.GetClipboardData(CF_HDROP)
        if not h:
            return None
        n = qf(h, 0xFFFFFFFF, None, 0)
        out = []
        for i in range(n):
            ln = qf(h, i, None, 0)
            if not ln:
                continue
            buf = ctypes.create_unicode_buffer(ln + 1)
            qf(h, i, buf, ln + 1)
            p = buf.value
            if p and p.lower().endswith(exts):
                out.append(p)
        return out or None
    finally:
        user32.CloseClipboard()


def clipboard_format_summary():
    """枚举当前剪贴板格式名（诊断用，粘贴失败时提示用户剪贴板里到底是什么）。"""
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return ""
    user32 = windll.user32
    KNOWN = {1: "CF_TEXT", 2: "CF_BITMAP", 7: "CF_OEMTEXT", 8: "CF_DIB",
             13: "CF_UNICODETEXT", 15: "CF_HDROP", 16: "CF_LOCALE", 17: "CF_DIBV5"}
    if not user32.OpenClipboard(0):
        return ""
    try:
        names = []
        f = 0
        while True:
            f = user32.EnumClipboardFormats(f)
            if not f:
                break
            nm = KNOWN.get(f)
            if nm is None:
                buf = ctypes.create_unicode_buffer(256)
                if user32.GetClipboardFormatNameW(f, buf, 256):
                    nm = buf.value
                else:
                    nm = "fmt%d" % f
            names.append(nm)
        return ", ".join(names)
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


# ---- 选文件夹：两条 Windows 路 ----
# 领导 09-29 给了张截图要"图二那种窗口"（上面有地址栏/面包屑、中间是文件夹列表、
# 底下有"文件夹:"输入框和「选择文件夹」按钮）。那是 **IFileOpenDialog + FOS_PICKFOLDERS**；
# 我们原来用的 `SHBrowseForFolderW` 是"浏览文件夹"那棵老树，不是同一个东西。
# ⚠ 下面这些 GUID 与虚表槽号**不是抄来的、是在本机验过的**（2026-09-29）：
#   CoInitializeEx -> CoCreateInstance(CLSID_FileOpenDialog, IID_IFileOpenDialog) = S_OK；
#   SetOptions(槽9)/GetOptions(槽10) 写 0x60 读回含 0x60；SetTitle(槽17)=S_OK；
#   未 Show 就调 GetResult(槽20) 返回 0x8000FFFF（**报错误码而不是崩** = 槽号没数错）；
#   SHCreateItemFromParsingName + GetDisplayName(槽5, SIGDN_FILESYSPATH) 原样取回路径。
# 按本文件规矩：COM 每一步都收 HRESULT，非 0 就写进 `last_err`，绝不静默返回 None。
_CLSID_FILEOPEN = "{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}"
_IID_FILEOPEN = "{D57C7288-D4AD-4768-BE02-9D969532D960}"
_IID_SHELLITEM = "{43826D1E-E718-42EE-BC55-A1E261C37BFE}"
_SIGDN_FILESYSPATH = 0x80058000
_FOS_PICKFOLDERS = 0x00000020
_FOS_FORCEFILESYSTEM = 0x00000040
_FOS_PATHMUSTEXIST = 0x00000800
_E_ABORTED_BY_USER = 0x800704C7        # 用户按了取消 / 关掉了窗口


class _GUID(ctypes.Structure):
    _fields_ = [("l", ctypes.c_ulong), ("w1", ctypes.c_ushort), ("w2", ctypes.c_ushort),
                ("b", (ctypes.c_ubyte * 8))]


def _guid(text):
    g = _GUID()
    r = ctypes.windll.ole32.CLSIDFromString(text, ctypes.byref(g))
    if r != 0:
        raise RuntimeError("CLSIDFromString(%s) -> 0x%08X" % (text, r & 0xFFFFFFFF))
    return g


def _com_call(obj, slot, argtypes=None, restype=ctypes.c_long):
    """按**虚表槽号**调 COM 方法。ctypes 没有 comtypes 那种自动绑定，
    所以手动取 `vtable[slot]` 再包成 WINFUNCTYPE（第一个参数是指针自己）。"""
    vt = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents[slot]
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *(argtypes or []))
    return proto(vt)


def _shell_item_path(item):
    """IShellItem -> 文件系统路径（槽 5 = GetDisplayName，返回的串要用 CoTaskMemFree 放）。"""
    pp = ctypes.c_void_p()
    hr = _com_call(item, 5, [ctypes.c_int,
                             ctypes.POINTER(ctypes.c_void_p)])(
        item, ctypes.c_int(_SIGDN_FILESYSPATH), ctypes.byref(pp))
    if hr != 0 or not pp:
        raise RuntimeError("GetDisplayName -> 0x%08X" % (hr & 0xFFFFFFFF))
    try:
        return ctypes.cast(pp, ctypes.c_wchar_p).value
    finally:
        ctypes.windll.ole32.CoTaskMemFree(pp)


def _pick_folder_com(title, initial, owner_hwnd):
    """新版那个"选择文件夹"窗口。→ 路径 / None=用户按了取消；做不到就抛。"""
    ole = ctypes.windll.ole32
    # C4D 主线程有没有初始化过 COM 不确定。`S_FALSE(=1)` 表示"早就初始化过了"，能用，
    # 但**只有真由我们初始化的那次才 CoUninitialize** —— 否则会把 C4D 自己的 COM 关掉。
    mine = (ole.CoInitializeEx(None, 0x2) & 0xFFFFFFFF) == 0     # 0x2 = COINIT_APARTMENTTHREADED
    dlg = ctypes.c_void_p()
    try:
        hr = ole.CoCreateInstance(ctypes.byref(_guid(_CLSID_FILEOPEN)), None, 1,  # INPROC_SERVER
                                  ctypes.byref(_guid(_IID_FILEOPEN)), ctypes.byref(dlg))
        if hr != 0 or not dlg:
            raise RuntimeError("CoCreateInstance -> 0x%08X" % (hr & 0xFFFFFFFF))
        opts = _FOS_PICKFOLDERS | _FOS_FORCEFILESYSTEM | _FOS_PATHMUSTEXIST
        hr = _com_call(dlg, 9, [ctypes.c_ulong])(dlg, opts)        # SetOptions
        if hr != 0:
            raise RuntimeError("SetOptions -> 0x%08X" % (hr & 0xFFFFFFFF))
        if title:
            buf = ctypes.create_unicode_buffer(title)
            _com_call(dlg, 17, [ctypes.c_void_p])(                 # SetTitle
                dlg, ctypes.cast(buf, ctypes.c_void_p))
        if initial and os.path.isdir(initial):
            si = ctypes.c_void_p()
            b = ctypes.create_unicode_buffer(initial)
            # 定位到"当前已经设的那个目录"，不然每次都得从上次停的地方翻回去
            hr = ctypes.windll.shell32.SHCreateItemFromParsingName(
                b, None, ctypes.byref(_guid(_IID_SHELLITEM)), ctypes.byref(si))
            if hr == 0 and si:
                _com_call(dlg, 12, [ctypes.c_void_p])(dlg, si)     # SetFolder
                _com_call(si, 2)(si)                               # Release
        hr = _com_call(dlg, 3, [ctypes.c_void_p])(dlg, owner_hwnd or 0)   # Show
        if hr != 0:
            if (hr & 0xFFFFFFFF) == _E_ABORTED_BY_USER:
                return None          # 干净地按了取消 —— 和"做不到"必须分开（S1 那条老教训）
            raise RuntimeError("Show -> 0x%08X" % (hr & 0xFFFFFFFF))
        item = ctypes.c_void_p()
        hr = _com_call(dlg, 20, [ctypes.POINTER(ctypes.c_void_p)])(
            dlg, ctypes.byref(item))                               # GetResult
        if hr != 0 or not item:
            raise RuntimeError("GetResult -> 0x%08X" % (hr & 0xFFFFFFFF))
        try:
            return _shell_item_path(item)
        finally:
            _com_call(item, 2)(item)                               # Release
    finally:
        if dlg:
            try:
                _com_call(dlg, 2)(dlg)                             # Release
            except Exception:
                pass
        if mine:
            try:
                ole.CoUninitialize()
            except Exception:
                pass


def _pick_folder_tree(title):
    """老那棵"浏览文件夹"树。新版拿不到东西时的退路（做不到就抛，由 `pick_folder` 记原因）。"""
    windll = ctypes.windll

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [("hwndOwner", wintypes.HWND),
                    ("pidlRoot", ctypes.c_void_p),
                    ("pszDisplayName", wintypes.LPWSTR),
                    ("lpszTitle", wintypes.LPCWSTR),
                    ("ulFlags", wintypes.UINT),
                    ("lpfn", ctypes.c_void_p),
                    ("lParam", wintypes.LPARAM),
                    ("iImage", ctypes.c_int)]

    name_buf = ctypes.create_unicode_buffer(260)
    bi = BROWSEINFOW()
    bi.hwndOwner = None
    bi.pidlRoot = None
    # r327：**这里必须 cast**。`create_unicode_buffer(260)` 给的是 `c_wchar_Array_260`，
    # 而字段声明是 `LPWSTR` —— ctypes 在**赋值那一刻**就抛
    # `TypeError: incompatible types, c_wchar_Array_260 instance instead of c_wchar_p instance`，
    # 于是 `SHBrowseForFolderW` 根本没被调用到，**对话框压根不弹**。
    # 真机凭据（`debug.log` 09-29 15:42:56，领导连点 8 次）：
    #   `pick_folder -> None clip_err='pick_folder TypeError: incompatible types, ...'`
    # r319 只修了「导出名在 shell32 不在 ole32」，这条排在它前面，所以「浏览…」照旧没反应。
    bi.pszDisplayName = ctypes.cast(name_buf, wintypes.LPWSTR)
    bi.lpszTitle = title
    bi.ulFlags = 0x00000040      # BIF_RETURNONLYFSDIRS：只让选真实文件夹
    sbf = windll.shell32.SHBrowseForFolderW
    sbf.argtypes = [ctypes.POINTER(BROWSEINFOW)]
    sbf.restype = ctypes.c_void_p
    pidl = sbf(ctypes.byref(bi))
    if not pidl:
        return None              # 用户取消
    path_buf = ctypes.create_unicode_buffer(1024)
    # r319：这个导出在 **shell32，不在 ole32**（本机实测：`windll.ole32.` 那个名字抛
    # AttributeError）。注意 `CoTaskMemFree` 是真的在 ole32（pidl 由 shell 内存分配器发），别跟着改。
    gpf = windll.shell32.SHGetPathFromIDListW
    gpf.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    gpf.restype = wintypes.BOOL
    ok = gpf(pidl, path_buf)
    free = windll.ole32.CoTaskMemFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = None
    free(pidl)                   # pidl 是 shell 分配的，不放就漏
    return path_buf.value if ok else None


def pick_folder(title="选择保存文件夹", initial=None, owner_hwnd=None):
    """Win32 选一个**文件夹** → 路径；**用户取消返回 None**；做不到也返回 None，
    但会把原因写进 `clip.last_err`（调用方负责把两件事分开说 —— S1 那条老教训）。
    为什么走 Win32：C4D 那边只有选**文件**的 `c4d.storage.LoadFile()`，
    选目录的接口**已经实测没有**（`debug.log` 里 `storage 选目录 API: []` 共 8 次采样）。
    r327：换成领导要的那种窗口（`IFileOpenDialog` + `FOS_PICKFOLDERS`，带地址栏和「选择文件夹」按钮），
    老树形框 `_pick_folder_tree` 留作退路：新版任何一步失败都会落回去，两条的失败原因都留下。"""
    globals()["last_err"] = ""
    try:
        return _pick_folder_com(title, initial, owner_hwnd)
    except Exception as e:
        globals()["last_err"] = "IFileOpenDialog %s: %s -> 退回旧树形框" % (type(e).__name__, e)
    try:
        return _pick_folder_tree(title)
    except Exception as e2:
        globals()["last_err"] = "%s | 旧树形框也失败 %s: %s" % (
            globals().get("last_err", ""), type(e2).__name__, e2)
        return None

# r280：删掉了 `cursor_pos()`（ctypes GetCursorPos 取屏幕坐标）。它唯一的调用者是缩放档位框，
# 那批死代码一起清掉了。**要再需要屏幕坐标时照 `pick_folder` 的写法来**：结构体字段与
# `argtypes`/`restype` 全显式声明（漏声明 = 静默丢数据），细节见 docs/c4d-api-reality.md。


def screen_size():
    """主屏像素尺寸 (w, h)；拿不到返回 None。

    r295 加的：给模态弹窗算位置用。`GeDialog.Open` 不传 xpos/ypos 时缺省是 -1,-1，
    官方文档写明那等于**在鼠标指针处打开**——点「生成」时鼠标就在下面那颗按钮上，
    所以提示框一直弹在屏幕底部（领导 09-23 要求往上挪）。
    按本文件规矩：`argtypes`/`restype` 全显式声明（漏声明 = 静默丢数据）。
    """
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    try:
        user32 = windll.user32
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int
        w = user32.GetSystemMetrics(0)      # SM_CXSCREEN：主屏宽
        h = user32.GetSystemMetrics(1)      # SM_CYSCREEN：主屏高
    except Exception as e:
        globals()["last_err"] = "%s: %s" % (type(e).__name__, e)
        return None
    if w < 320 or h < 240:
        return None
    return int(w), int(h)


def cursor_monitor_rect():
    """鼠标指针所在**那块显示器**的工作区矩形 (x1, y1, x2, y2)；拿不到返回 None。

    双屏必需：`screen_size()` 只给主屏，而领导 09-24 的截图证明按主屏算会把弹窗整颗弹到另一台屏上。
    三个调用全是标准 Win32，不碰 C4D API：`GetCursorPos` → `MonitorFromPoint` → `GetMonitorInfoW`。
    返回的是**工作区**（rcWork，不含任务栏），拿来摆窗口不会压住任务栏。
    按本文件规矩：结构体字段与 `argtypes`/`restype` 全显式声明。
    """
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    try:
        user32 = windll.user32

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                        ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

        user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        user32.GetCursorPos.restype = wintypes.BOOL
        user32.MonitorFromPoint.argtypes = [POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL

        pt = POINT()
        if not user32.GetCursorPos(ctypes.byref(pt)):
            return None
        MONITOR_DEFAULTTONEAREST = 2
        hmon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
        if not hmon:
            return None
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return None
        r = mi.rcWork
    except Exception as e:
        globals()["last_err"] = "%s: %s" % (type(e).__name__, e)
        return None
    if r.right - r.left < 320 or r.bottom - r.top < 240:
        return None
    return int(r.left), int(r.top), int(r.right), int(r.bottom)
