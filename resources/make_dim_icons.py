from PIL import Image
import os

SRC = "."
OUT = "./dim"
DIM = 0.55  # 亮度系数：0.55 近似 C4D 原生不可用态的压暗程度

os.makedirs(OUT, exist_ok=True)

for f in ["a.tif", "b.tif", "compare.tif", "swap.tif", "设置.tif"]:
    path = os.path.join(SRC, f)
    if not os.path.exists(path):
        print(f"skip {f}: not found")
        continue
    im = Image.open(path).convert("RGB")
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            px[x, y] = (int(r * DIM), int(g * DIM), int(b * DIM))
    out_path = os.path.join(OUT, f)
    im.save(out_path)
    print(f"saved {out_path}")
