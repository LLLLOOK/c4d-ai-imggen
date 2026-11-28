# -*- coding: utf-8 -*-
"""离线守卫：剪贴板 DIB → BMP 的**像素起点**必须算对（体检报告 A7）。

来历：从 PS / 部分截图工具粘进来的参考图会偏色或整条错位，而日志只有"粘贴成功"。
根因是 `_dib_to_bmp` 里那句 `extra = 12 if comp == 3`：
① BI_BITFIELDS 那 12 字节掩码**只在 40 字节旧头之后**，BITMAPV4HEADER(108)/V5HEADER(124)
   自己就把掩码装在头里，再加 12 就凭空多出一截；
② 带调色板的 8/4/1 位 DIB **从没算过调色板**。
两种都让写出去的 BMP 头里 `bfOffBits` 骗人。旧版这条**零测试覆盖**。

不需要 C4D、不碰剪贴板：`_dib_to_bmp` 是纯字节函数，直接喂构造出来的 DIB。
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import clip                                              # noqa: E402


def dib(hdr=40, w=4, h=2, bpp=24, comp=0, clr_used=0, extra_bytes=b"", pixels=None):
    """拼一个未压缩 DIB：头 + （可选掩码）+（可选调色板）+ 像素。"""
    stride = ((w * bpp + 31) // 32) * 4
    if pixels is None:
        pixels = bytes(bytearray((i * 7 + j) % 256
                                 for i in range(h) for j in range(stride)))
    head = struct.pack("<IiiHHIIiiII", hdr, w, -h, 1, bpp, comp,
                       len(pixels), 0, 0, clr_used, 0)
    if len(head) < hdr:                       # V4/V5：把尾部字段补到声明的头长
        head = head + bytes(hdr - len(head))
    pal = extra_bytes
    return head + pal + pixels


def off_of(bmp):
    """读回 BMP 文件头里声明的像素起点（第 10 字节起 4 字节）。"""
    return struct.unpack_from("<I", bmp, 10)[0]


def check(name, got, want):
    if got != want:
        print("   FAIL %s：得到 %r，期望 %r" % (name, got, want))
        return 1
    print("   OK   %s" % name)
    return 0


def main():
    bad = 0
    print("--- 1 像素起点：旧头/位域/V4V5/调色板 ---")
    # 24 位 BI_RGB，40 字节头：14 + 40
    b = clip._dib_to_bmp(dib())
    bad += check("24位 BI_RGB(40 头) = 54", off_of(b), 54)
    # 32 位 BI_BITFIELDS，40 字节头：掩码跟在头后面，+12
    b = clip._dib_to_bmp(dib(bpp=32, comp=3,
                             extra_bytes=bytes(12)))
    bad += check("32位 位域(40 头) = 66", off_of(b), 14 + 40 + 12)
    # V5 头(124) + BI_BITFIELDS：掩码**已经在头里**，不许再加 12（这就是 A7 的第①条）
    b = clip._dib_to_bmp(dib(hdr=124, bpp=32, comp=3))
    bad += check("32位 位域(V5 头) = 138（不再 +12）", off_of(b), 14 + 124)
    # V4 头(108) 同理
    b = clip._dib_to_bmp(dib(hdr=108, bpp=32, comp=3))
    bad += check("32位 位域(V4 头) = 122", off_of(b), 14 + 108)
    # 8 位 + 满表 256 项：biClrUsed=0 表示"用满"，14+40+1024（A7 的第②条）
    b = clip._dib_to_bmp(dib(bpp=8, extra_bytes=bytes(256 * 4)))
    bad += check("8 位 BI_RGB 满调色板 = 1078", off_of(b), 14 + 40 + 256 * 4)
    # 8 位 + biClrUsed=4：只算 4 项
    b = clip._dib_to_bmp(dib(bpp=8, clr_used=4, extra_bytes=bytes(4 * 4)))
    bad += check("8 位 biClrUsed=4 = 70", off_of(b), 14 + 40 + 16)
    # 4 位满表 = 16 项
    b = clip._dib_to_bmp(dib(bpp=4, w=8, extra_bytes=bytes(16 * 4)))
    bad += check("4 位 BI_RGB 满调色板 = 14+40+64", off_of(b), 14 + 40 + 64)

    print("--- 2 算不出可信起点就不许声称是 BMP ---")
    clip.last_err = ""
    got = clip._dib_to_bmp(dib(bpp=24, pixels=b"\x00" * 8))     # 像素被截断
    bad += check("截断的 DIB 拒收", got, None)
    bad += check("拒收时留下原因", bool(clip.last_err), True)
    bad += check("RLE 压缩不认", clip._dib_to_bmp(dib(bpp=8, comp=1)), None)
    bad += check("短于 40 字节的输入不认", clip._dib_to_bmp(b"BM\x01\x02"), None)
    bad += check("头长 <40（BITMAPCOREHEADER）不认",
                 clip._dib_to_bmp(dib(hdr=12)), None)

    print("--- 3 转出来的 BMP 要能被 bmp_to_png 原样读回去（起点错的画会糊/错位） ---")
    src = dib(bpp=32, comp=3, extra_bytes=bytes(12))
    bmp = clip._dib_to_bmp(src)
    png = clip.bmp_to_png(bmp)
    bad += check("32位位域 BMP 能转成 PNG", png is not None, True)
    if png:
        w, h = struct.unpack_from(">II", png, 16)
        bad += check("PNG 尺寸跟原 DIB 一致", (w, h), (4, 2))
        bad += check("PNG 文件头", png[:8], b"\x89PNG\r\n\x1a\n")
    bmp24 = clip._dib_to_bmp(dib(bpp=24))
    png24 = clip.bmp_to_png(bmp24)
    bad += check("24位 BMP 能转成 PNG", png24 is not None, True)
    if png24:
        w, h = struct.unpack_from(">II", png24, 16)
        bad += check("24位 PNG 尺寸一致", (w, h), (4, 2))

    print("DIB 像素起点 %s" % ("全过" if not bad else "有 %d 处不对" % bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
