# -*- coding: utf-8 -*-
"""一次性脚本：生成 4 个 24×24 图标 .tif，与 C4D Picture Viewer 工具栏真实像素 1:1。

ROI 自动检测（不依赖手算绝对坐标，兼容各种 DPI）：
- 读 ref 图的"工具栏行范围"（垂直比例 [12%, 88%] H）作为搜索区
- 跳过前 2 列（左侧竖线分隔条）
- 列方向做"是否有笔划"判定（lum >= 63），连续亮段视为一个图标
- 取最左 4 个段，按顺序映射到 compare / a / b / swap；多出的（如最右 chevron）丢弃
- compare 图标自身天然分两断（rect+arrow），通过段合并 gap<=3 解决

旧版硬编码 ROI (12,14,32,28)/(44,14,72,28)/(84,14,128,28) 是从更早期更大的 ref 图抠的，
145x60 ref 上完全错位，故抛弃。swap 旧用 _draw_swap_geom 手画近似，现也走像素提取。

输出到 <plugin>/resources/。"""
from __future__ import annotations
import os
import sys

import numpy as np
from PIL import Image

PLUGIN_DIR = r"C:\Users\LLLL\AppData\Roaming\Maxon\C4D 2026.0.0_61A32EAC\plugins\ai_imggen"
RES_DIR = os.path.join(PLUGIN_DIR, "resources")
REF_PATH = os.path.join(RES_DIR, "_ref_pv.png")

ICON_NAMES = ("compare", "a", "b", "swap")

FG = (218, 220, 226, 255)
LUM_THRESHOLD = 63
SIZE = 24

# 自动 ROI 参数
ROW_Y_FRAC = (0.12, 0.88)        # 工具栏行范围（占总高的比例）
COL_SKIP_LEFT = 2                 # 跳过最左 N 列（竖线分隔条）
GAP_MERGE = 3                     # 段间空隙 <= 此值视为同一图标（处理 compare 内"rect+arrow"两断）
MIN_SEG_W = 5                     # 段最小宽度（过滤噪声）
SEG_PAD = 1                       # 段四周 padding
ICON_COUNT = 4                    # 取前 N 个段


def _detect_segments(arr: np.ndarray) -> list[tuple[int, int]]:
    """扫描 toolbar 行范围，按列方向找连续亮像素段。返回 [(l, r), ...] 闭区间。"""
    H, W = arr.shape
    y0 = int(H * ROW_Y_FRAC[0])
    y1 = int(H * ROW_Y_FRAC[1])
    band = (arr[y0:y1, COL_SKIP_LEFT:] >= LUM_THRESHOLD).astype(np.uint8)
    # col_any[i] = 第 (COL_SKIP_LEFT+i) 列在 band 内是否有任何亮像素
    col_any = band.any(axis=0).astype(np.uint8)
    # run-length：找 1 段起始与结束
    raw: list[tuple[int, int]] = []
    i = 0
    n = len(col_any)
    while i < n:
        if col_any[i] == 1:
            j = i
            while j < n and col_any[j] == 1:
                j += 1
            raw.append((i, j - 1))
            i = j
        else:
            i += 1
    # 合并 gap <= GAP_MERGE 的相邻段（compare 的 rect+arrow 例外）
    merged: list[tuple[int, int]] = []
    for seg in raw:
        if merged and (seg[0] - merged[-1][1] - 1) <= GAP_MERGE:
            merged[-1] = (merged[-1][0], seg[1])
        else:
            merged.append(seg)
    # 过滤太窄段
    merged = [s for s in merged if (s[1] - s[0] + 1) >= MIN_SEG_W]
    # 还原到原始 col 坐标
    return [(l + COL_SKIP_LEFT, r + COL_SKIP_LEFT) for (l, r) in merged]


def _seg_to_roi(arr: np.ndarray, seg: tuple[int, int]) -> tuple[int, int, int, int]:
    """段 (l, r) 在列范围；在 y 方向找笔划的上下边界（首尾 1 行 padding）→ (l, t, r, b) 闭区间。"""
    H, W = arr.shape
    l, r = seg
    band = (arr[:, l:r + 1] >= LUM_THRESHOLD).astype(np.uint8)
    row_any = band.any(axis=1)
    ys = np.where(row_any)[0]
    if ys.size == 0:
        t, b = 0, H - 1
    else:
        t = max(0, int(ys[0]) - SEG_PAD)
        b = min(H - 1, int(ys[-1]) + SEG_PAD)
    l = max(0, l - SEG_PAD)
    r = min(W - 1, r + SEG_PAD)
    return (l, t, r, b)


def _new_bg() -> Image.Image:
    return Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))


def _extract_from_ref(arr: np.ndarray, l: int, t: int, r: int, b: int) -> Image.Image:
    """从 arr (灰度 numpy) 抠出 ROI：亮像素留作笔划 (FG)，其它透明。最后 resize 到 24x24 (NEAREST)。"""
    crop = Image.fromarray(arr[t:b + 1, l:r + 1]).convert("L")
    w, h = crop.size
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    src = crop.load()
    dst = out.load()
    for y in range(h):
        for x in range(w):
            if src[x, y] >= LUM_THRESHOLD:
                dst[x, y] = FG
    return out.resize((SIZE, SIZE), Image.NEAREST)


def main() -> int:
    if not os.path.exists(REF_PATH):
        print(f"FAIL: ref 不存在: {REF_PATH}", file=sys.stderr)
        return 1
    if not os.path.isfile(REF_PATH) or os.path.getsize(REF_PATH) < 100:
        print(f"FAIL: ref 文件异常: {REF_PATH}", file=sys.stderr)
        return 1

    ref_rgb = Image.open(REF_PATH).convert("RGBA")
    W, H = ref_rgb.size
    arr = np.array(ref_rgb.convert("L"))
    print(f"ref: {REF_PATH}  size=({W}, {H})")

    segs = _detect_segments(arr)
    if len(segs) < ICON_COUNT:
        print(f"FAIL: 只找到 {len(segs)} 个图标段，需要 {ICON_COUNT}", file=sys.stderr)
        return 2
    segs = segs[:ICON_COUNT]

    os.makedirs(RES_DIR, exist_ok=True)
    for name, seg in zip(ICON_NAMES, segs):
        l, t, r, b = _seg_to_roi(arr, seg)
        print(f"  {name:8s} seg=cols{seg[0]}-{seg[1]}  roi=({l},{t})..({r},{b})  {r - l + 1}x{b - t + 1}")
        img = _extract_from_ref(arr, l, t, r, b)
        out = os.path.join(RES_DIR, "%s.tif" % name)
        img.save(out, format="TIFF")
        print(f"  wrote {name}: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
