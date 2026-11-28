from PIL import Image
import os

SRC = "."
OUT = r"C:\Users\LLLL\Documents\ai_imggen_ref\pv_native\transparent"
OUT_DIM = r"C:\Users\LLLL\Documents\ai_imggen_ref\pv_native\transparent_dim"
BG = (64, 64, 64)      # 当前图标背景色，将被转为透明
BG_TOL = 18            # 背景容差
MATTE = (43, 43, 43)   # alpha=0 像素的 RGB（防止缩放黑边）
DIM = 0.55             # 禁用态字形亮度系数

os.makedirs(OUT, exist_ok=True)
os.makedirs(OUT_DIM, exist_ok=True)

for f in ["a.tif", "b.tif", "compare.tif", "swap.tif", "设置.tif"]:
    path = os.path.join(SRC, f)
    if not os.path.exists(path):
        print(f"skip {f}: not found")
        continue
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    px = im.load()
    out = Image.new("RGBA", (w, h), (*MATTE, 0))
    out_px = out.load()
    out_dim = Image.new("RGBA", (w, h), (*MATTE, 0))
    out_dim_px = out_dim.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            d = abs(r - BG[0]) + abs(g - BG[1]) + abs(b - BG[2])
            if d <= BG_TOL:
                # 背景 → 透明（matte 设为按钮底色 43 灰）
                out_px[x, y] = (*MATTE, 0)
                out_dim_px[x, y] = (*MATTE, 0)
            else:
                # 字形 → 保留原色，alpha 按距离背景过渡
                alpha = min(255, max(0, int((d - BG_TOL) * 4)))
                out_px[x, y] = (r, g, b, alpha)
                dr = int(r * DIM)
                dg = int(g * DIM)
                db = int(b * DIM)
                out_dim_px[x, y] = (dr, dg, db, alpha)
    out.save(os.path.join(OUT, f))
    out_dim.save(os.path.join(OUT_DIM, f))
    print(f"saved {OUT}/{f}  +  {OUT_DIM}/{f}")
