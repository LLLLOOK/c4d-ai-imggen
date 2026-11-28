"""把工具条图标处理成"透明底 + 小圆角"版本。

用法（在 resources/ 目录下运行）：
    python make_rounded_icons.py

输出到 pv_native/rounded_alpha/，不改变原图。可直接把生成的 .tif
复制出来覆盖原图测试；C4D 重启后生效。
"""
from PIL import Image, ImageDraw, ImageChops
import os
import glob

RES_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = r"C:\Users\LLLL\Documents\ai_imggen_ref\pv_native" + os.sep + "rounded_alpha"   # r320：pv_native 已挪出插件目录（64MB 参考图，代码不读）
os.makedirs(OUT_DIR, exist_ok=True)

FILES = ["a.tif", "b.tif", "compare.tif", "swap.tif", "设置.tif"]

# 在 71x71 源图上的圆角半径；缩到 28x28 按钮后显示约 radius * 28/71 px
RADIUS = 8

# 当前图标背景近似 (64,64,64)，容差±18（覆盖抗锯齿边缘过渡）
BG = (64, 64, 64)
BG_TOL = 18


def process(path, radius=RADIUS, bg=BG, tol=BG_TOL):
    im = Image.open(path).convert("RGBA")
    w, h = im.size

    # 1) 把背景像素变透明（保留字形及抗锯齿过渡的 alpha）
    r, g, b, a = im.split()
    mask = Image.new("L", (w, h), 0)
    pix = im.load()
    m = mask.load()
    for y in range(h):
        for x in range(w):
            pr, pg, pb, pa = pix[x, y]
            dist = abs(pr - bg[0]) + abs(pg - bg[1]) + abs(pb - bg[2])
            if dist <= tol:
                m[x, y] = 0
            else:
                # 离背景越远的像素越不透明
                alpha = min(255, max(0, int((dist - tol) * 4)))
                m[x, y] = alpha

    # 2) 做圆角 mask：四个角切掉
    corner = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(corner)
    r2 = radius * 2
    # 左上
    draw.pieslice([0, 0, r2, r2], 180, 270, fill=0)
    draw.rectangle([0, 0, radius, radius], fill=0)
    # 右上
    draw.pieslice([w - r2, 0, w, r2], 270, 360, fill=0)
    draw.rectangle([w - radius, 0, w, radius], fill=0)
    # 左下
    draw.pieslice([0, h - r2, r2, h], 90, 180, fill=0)
    draw.rectangle([0, h - radius, radius, h], fill=0)
    # 右下
    draw.pieslice([w - r2, h - r2, w, h], 0, 90, fill=0)
    draw.rectangle([w - radius, h - radius, w, h], fill=0)

    # 3) 合并 alpha：字形 alpha × 圆角 mask
    final_alpha = ImageChops.multiply(mask, corner)
    im.putalpha(final_alpha)
    return im


def main():
    for name in FILES:
        src = os.path.join(RES_DIR, name)
        if not os.path.exists(src):
            print(f"skip missing: {name}")
            continue
        out = process(src)
        dst = os.path.join(OUT_DIR, name)
        # 保存未压缩 TIFF，带 alpha；C4D BaseBitmap.InitWith 兼容性最好
        out.save(dst, format="TIFF", compression="none")
        print(f"saved {dst}")


if __name__ == "__main__":
    main()
