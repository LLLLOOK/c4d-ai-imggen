"""把工具条图标处理成圆角版本（两版对比）。

用法（在 resources/ 目录下运行）：
    python make_rounded_icons_v2.py

输出：
- pv_native/rounded_opaque_43corner/  （推荐）
  不透明图标：背景保持 (64,64,64)，四角填 (43,43,43) 与按钮底色一致。
  无 alpha，不存在黑边/黑角问题，圆角可见。

- pv_native/rounded_alpha_43matte/  （透明底备选）
  背景透明，但 alpha=0 的像素 RGB 强制为 (43,43,43) 作为 matte，
  尽量减少 C4D 缩放时渗黑。选中态下蓝底会整体透出。

测试时把任一目录里的 .tif/.png 复制到 resources/ 覆盖原图，C4D 重启生效。
"""
from PIL import Image, ImageDraw, ImageChops
import os

RES_DIR = os.path.dirname(os.path.abspath(__file__))
FILES = ["a.tif", "b.tif", "compare.tif", "swap.tif", "设置.tif"]

BG_SOURCE = (64, 64, 64)   # 当前图标背景
BG_TARGET = (43, 43, 43)   # C4D 按钮底色 / matte 色
RADIUS = 8                 # 71x71 源图上的圆角半径
TOL = 18                   # 背景识别容差


def corner_mask(size, radius):
    w, h = size
    mask = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(mask)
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
    return mask


def process_opaque(path, radius=RADIUS):
    """不透明方案：背景 (64,64,64)，四角 (43,43,43)。"""
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    out = Image.new("RGBA", (w, h), (*BG_SOURCE, 255))
    pix = im.load()
    op = out.load()
    cm = corner_mask((w, h), radius)

    for y in range(h):
        for x in range(w):
            r, g, b, a = pix[x, y]
            dist = abs(r - BG_SOURCE[0]) + abs(g - BG_SOURCE[1]) + abs(b - BG_SOURCE[2])
            is_bg = dist <= TOL
            is_corner = cm.getpixel((x, y)) == 0
            if is_corner:
                op[x, y] = (*BG_TARGET, 255)
            elif is_bg:
                op[x, y] = (*BG_SOURCE, 255)
            else:
                # 字形：保留原色，不透明
                alpha = min(255, max(0, int((dist - TOL) * 4)))
                op[x, y] = (r, g, b, 255)
    return out.convert("RGB")  # 无 alpha，存 RGB TIFF


def process_transparent(path, radius=RADIUS):
    """透明底方案：背景透明，matte=(43,43,43)。"""
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    out = Image.new("RGBA", (w, h), (*BG_TARGET, 0))
    pix = im.load()
    op = out.load()
    cm = corner_mask((w, h), radius)

    for y in range(h):
        for x in range(w):
            r, g, b, a = pix[x, y]
            dist = abs(r - BG_SOURCE[0]) + abs(g - BG_SOURCE[1]) + abs(b - BG_SOURCE[2])
            is_bg = dist <= TOL
            is_corner = cm.getpixel((x, y)) == 0
            if is_bg or is_corner:
                # 透明，但 RGB 保留 matte 色，避免 C4D 缩放渗黑
                op[x, y] = (*BG_TARGET, 0)
            else:
                # 字形：根据离背景距离给 alpha
                alpha = min(255, max(0, int((dist - TOL) * 4)))
                op[x, y] = (r, g, b, alpha)
    return out


def main():
    out_opaque = r"C:\Users\LLLL\Documents\ai_imggen_ref\pv_native" + os.sep + "rounded_opaque_43corner"
    out_alpha = r"C:\Users\LLLL\Documents\ai_imggen_ref\pv_native" + os.sep + "rounded_alpha_43matte"
    os.makedirs(out_opaque, exist_ok=True)
    os.makedirs(out_alpha, exist_ok=True)

    for name in FILES:
        src = os.path.join(RES_DIR, name)
        if not os.path.exists(src):
            print(f"skip missing: {name}")
            continue

        opaque = process_opaque(src)
        opaque.save(os.path.join(out_opaque, name), format="TIFF", compression="none")

        transparent = process_transparent(src)
        # 透明版用 PNG，TIFF 有时会丢弃 alpha=0 的 RGB
        base, _ = os.path.splitext(name)
        transparent.save(os.path.join(out_alpha, base + ".png"), format="PNG")

        print(f"saved {name} -> opaque + alpha")


if __name__ == "__main__":
    main()
