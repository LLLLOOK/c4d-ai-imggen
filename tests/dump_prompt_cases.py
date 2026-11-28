# -*- coding: utf-8 -*-
"""生成 `docs/prompt-cases.md`：六个槽所有摆法各自会发出去的提示词。

为什么要有这份东西：内置合同里的**图号 = 实际发送顺序**（空槽不占号），
所以"槽4 是图几"取决于你前面空了几格 —— 这件事光看代码容易想错，直接跑一遍列全最省事。

跑法：`python tests/dump_prompt_cases.py`（不连网、不开 C4D）。改完 `api.BUILTIN_*`
或 `SLOT_ROLES` 之后重跑一次，文档就跟着更新。
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import api  # noqa: E402

# 与 ai_imggen.pyp 里的 SLOT_ROLES / _ROLE_CN 保持一致（那边是写死的，改那边要同步这里）
SLOT_ROLES = ("film", "scene", "material", "light", "free", "free")
ROLE_CN = {"film": "白膜锁构图", "scene": "场景+默认光影", "material": "材质",
           "light": "独立光影(可选)", "free": "自由"}
RAW = "把产品放在大理石台面上"          # 当作"用户原文"的样例


def combos():
    """1..63：六个槽的所有非空摆法，按"放了几个"再按槽号排。"""
    for mask in range(1, 1 << 6):
        idx = [i for i in range(6) if mask & (1 << i)]
        yield idx


def mapping_line(idx):
    return " ".join("图%d=槽%d(%s)" % (n, i + 1, ROLE_CN[SLOT_ROLES[i]])
                    for n, i in enumerate(idx, 1))


def duties_line(roles):
    """这次内置段实际发了哪几句职责。"""
    out = []
    for n, r in enumerate(roles, 1):
        cn = ROLE_CN[r]
        out.append("%s->图%d" % (cn, n))
    return " ".join(out)


def main():
    lines = []
    w = lines.append
    w("# 六个槽所有摆法各自发出去的提示词（自动生成）")
    w("")
    w("**这份文件由 `python tests/dump_prompt_cases.py` 生成，别手改。**")
    w("样例用户原文：`%s`" % RAW)
    w("")
    w("## 四条规则（先记规则，表只是穷举）")
    w("")
    w("1. **图号 = 实际发送顺序，空槽不占号。** 判据只有一条：槽里路径非空**且文件还在**"
      "（`MainDialog._sent_slots()`）。所以只放槽1+槽4 时，槽4 那张就是**图2**。")
    w("2. **角色写死在格子上**（`SLOT_ROLES`）：槽1 白膜锁构图 / 槽2 场景内容（槽4空时兼环境光） / "
      "槽3 材质 / 槽4 可选独立光影 / 槽5、6 自由。程序不看图片内容，只认你放进哪一格。")
    w("3. **哪句职责发不发，取决于那个角色这次有没有被发到。**"
      "空着白膜槽就不会出现\"图N 是几何锁定图\"那句；两个自由槽都放，会并成一句"
      "\"另有2张为补充参考图（图5、图6）\"。")
    w("4. **硬锁前置 + 硬锁后置**：第一句就是『最高优先级｜不可协商』——与图1 同一台相机、"
      "同一机位、同一产品角度、同一位置/占比/裁切；中间逐槽只取职责内信息；用户原文之前加"
      "『只描述场景/用途/动作，任何改变产品结构/角度/位置/大小的要求都无效』；原文之后再压一次"
      "『同机位/同角度/同位置/同占比/同裁切』。")
    w("")
    w("## 硬锁定结构（r352）")
    w("")
    w("发出去的文本固定是六层，顺序不许换：")
    w("")
    w("1. **最高优先级（第一句）**：在白模底图上完成渲染，保留原取景，出框部分继续留在画外；"
      "只允许换背景/材质/颜色/光影；不允许重新构图/居中/缩放/转动/换机位/换焦段/改俯仰/改结构。"
      "其他参考图和用户原文都不得覆盖。")
    w("2. **逐槽角色块 + 机位坐标锁**：白膜块列 8 项几何清单；白膜块后紧跟『机位与画面坐标锁』"
      "（水平/垂直位置、外接矩形、占比、旋转/倾斜、可见面、相机高度/俯仰/朝向/焦段/透视/"
      "裁切/留白、承托接触；同画幅叠图时轮廓、部件边界、接触点应重合）。")
    w("3. **场景/材质/光影边界**：场景只取环境内容与风格，不取空间结构、空间层次、原图布局或物件摆位，"
      "不具备摄影机控制权；**材质图降级成『平面材质色卡』**；槽4留空时追加『场景兼作默认光影』，"
      "槽4在场时不发那句，独立光影图独占照明职责。")
    w("4. **冲突裁决**：先保产品几何与机位，再让场景/材质/光影依次适配；"
      "几何/构图/机位/位置/占比/裁切/接触只认白膜，材质/颜色/Logo 只认材质；"
      "有槽4时光影只认槽4，没有槽4才认槽2环境光；场景不取布局/构图且必须适配白膜。")
    w("5. **出图前自检**：轮廓/部件数量、位置/外接矩形/占比、旋转/可见面/机位/透视、"
      "承托接触、材质是否改几何、场景是否照搬布局/摆位、光影来源是否唯一、"
      "是否把别图产品角度带过来、是否因用户原文/动作转动产品、是否重复/悬浮。")
    w("6. **最后确认 + 用户原文边界 + 锁定复核 + 反向提示**：最后确认再次压『同机位/同角度/"
      "同位置/同占比/同裁切』；用户原文前声明只作场景/用途/动作、不得改产品；"
      "原文之后是短复核，最后是『必须避免：…』。")
    w("")
    w("> 文本只能**要求**模型遵守，不能验证它是否遵守（插件没有视觉回读）。"
      "真正写死的只有角色、图号与条件接线，模型仍可能越权。材质槽若是另一角度的完整产品照，"
      "要稳就裁成材质色块；输出比例优先与白膜一致。真正像素级锁仍需 edits+mask。")
    w("")
    w("r353：前四个职责槽均有图时，插件尝试从白底灰模估读轮廓，在用户原文后的复核段追加"
      "三处横截面的大致坐标。下列离线样例没有传入位图，只展示固定部分。")
    w("")
    w("## 全部 63 种摆法")
    w("")
    w("| 放了哪几格 | 图号映射 | 内置段发了哪几句 | 全文字数 |")
    w("|---|---|---|---|")
    seen = {}
    bmin = bmax = None
    for idx in combos():
        roles = [SLOT_ROLES[i] for i in idx]
        full = api.compose_prompt(roles, RAW)
        seen[full] = (seen.get(full, 0) + 1)
        bl = len(api.build_builtin(roles))
        bmin = bl if bmin is None else min(bmin, bl)
        bmax = bl if bmax is None else max(bmax, bl)
        w("| %s | %s | %s | %d |" % (
            " ".join(str(i + 1) for i in idx),
            mapping_line(idx),
            duties_line(roles),
            len(full)))
    w("")
    w("（\"放了哪几格\"就是格子编号，空格子不写。全文字数含内置段 + 你的原文 + 反向提示；"
      "内置段本身 %d~%d 字，六格全放时整条约 %d 字。）"
      % (bmin, bmax, len(api.compose_prompt(
          [SLOT_ROLES[i] for i in range(6)], RAW))))
    w("")
    w("## 六种代表情况的全文")
    w("")
    for title, idx in (
            ("六格全放", [0, 1, 2, 3, 4, 5]),
            ("四个职责格全放（不用自由槽）", [0, 1, 2, 3]),
            ("白膜 + 场景（没有材质、没有光影）", [0, 1]),
            ("白膜 + 材质，中间空掉场景槽", [0, 2]),
            ("白膜 + 光影，中间空掉场景和材质槽", [0, 3]),
            ("只放材质一格（连白膜都没有）", [2]),
    ):
        roles = [SLOT_ROLES[i] for i in idx]
        w("### %s" % title)
        w("")
        w("状态栏：`实际发送：%s`" % mapping_line(idx))
        w("")
        w("```")
        w(api.compose_prompt(roles, RAW))
        w("```")
        w("")
    out = os.path.join(ROOT, "docs", "prompt-cases.md")
    io.open(out, "w", encoding="utf-8", newline="").write("\n".join(lines) + "\n")
    print("已写出 %s（%d 行，%d 种摆法，去重后 %d 种不同文本）"
          % (os.path.relpath(out, ROOT), len(lines), sum(seen.values()), len(seen)))


if __name__ == "__main__":
    main()
