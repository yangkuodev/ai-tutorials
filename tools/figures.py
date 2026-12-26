"""生成 assets/ 里的图（SVG）。只用标准库。

    py -X utf8 tools/figures.py           # 重新生成全部的图
    py -X utf8 tools/figures.py --check   # 只检查 assets/ 里的图是不是最新的

每张图是下面的一个函数。图里的数字都来自对应那一篇的正文，或者是按正文里的公式算出来的；
位置是随手摆的示意图，图上都写了“示意”。改了正文里的数字，要回来改这里。

画法的约定（改图的时候保持一致）：
- 白底，四周一圈细边。很多阅读器是深色背景，透明底的图会看不清。
- 颜色只用下面这几个：强调用蓝色，第二个系列用橙色，陪衬用灰色。文字一律用深灰，不用系列的颜色。
- 柱子最宽 24，数据那一头是圆角；线宽 2；点的半径不小于 4，外面一圈白边。
- 网格线和坐标轴是细的实线；只有参考线（阈值、目标）用虚线。
"""
from __future__ import annotations

import math
import random
import sys
from xml.sax.saxutils import escape

import notes

ASSETS = notes.ROOT / "assets"

SURFACE = "#ffffff"
INK = "#191919"          # 主要的文字
INK2 = "#666666"         # 次要的文字：坐标轴、图例、注释
GRID = "#e7e7e7"         # 网格线
AXIS = "#c2c2c2"         # 坐标轴、基线
MUTED = "#c2c2c2"        # 陪衬的图形
SOFT = "#efefef"         # 陪衬的色块
BLUE = "#257de0"         # 系列 1，也是强调色
ORANGE = "#f47230"       # 系列 2
AQUA = "#00b894"         # 系列 3
BLUE_100, BLUE_150, BLUE_250 = "#cce3fd", "#b6d5f8", "#84b9f3"
CRITICAL = "#dc3c3d"     # 只用来表示“危险”，旁边一定配文字
FONT = 'system-ui, -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'


def text_width(s: str, size: float) -> float:
    """估算一行文字的宽度：汉字和全角标点按一个字宽，其余按半个多一点。"""
    return sum(size if ord(ch) > 0x2E7F else size * (0.32 if ch == " " else 0.58) for ch in s)


def num(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


class Svg:
    def __init__(self, width: int, height: int, title: str, desc: str) -> None:
        self.w, self.h, self.title, self.desc = width, height, title, desc
        self.items: list[str] = []

    def add(self, s: str) -> None:
        self.items.append(s)

    def rect(self, x, y, w, h, fill, rx=0, stroke=None, sw=1.0, opacity=None) -> None:
        extra = (f' stroke="{stroke}" stroke-width="{num(sw)}"' if stroke else "") + (
            f' opacity="{opacity}"' if opacity is not None else "")
        self.add(f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" rx="{num(rx)}" fill="{fill}"{extra}/>')

    def line(self, x1, y1, x2, y2, stroke=GRID, sw=1.0, dash=None, opacity=None) -> None:
        extra = (f' stroke-dasharray="{dash}"' if dash else "") + (f' opacity="{opacity}"' if opacity is not None else "")
        self.add(f'<line x1="{num(x1)}" y1="{num(y1)}" x2="{num(x2)}" y2="{num(y2)}" stroke="{stroke}" '
                 f'stroke-width="{num(sw)}" stroke-linecap="round"{extra}/>')

    def path(self, d, stroke=None, sw=2.0, fill="none", dash=None, opacity=None) -> None:
        extra = (f' stroke="{stroke}" stroke-width="{num(sw)}" stroke-linecap="round" stroke-linejoin="round"' if stroke else "")
        extra += (f' stroke-dasharray="{dash}"' if dash else "") + (f' opacity="{opacity}"' if opacity is not None else "")
        self.add(f'<path d="{d}" fill="{fill}"{extra}/>')

    def polyline(self, points, stroke, sw=2.0, dash=None) -> None:
        d = "M" + " L".join(f"{num(x)},{num(y)}" for x, y in points)
        self.path(d, stroke=stroke, sw=sw, dash=dash)

    def circle(self, cx, cy, r, fill, stroke=None, sw=0.0, opacity=None) -> None:
        extra = (f' stroke="{stroke}" stroke-width="{num(sw)}"' if stroke else "") + (
            f' opacity="{opacity}"' if opacity is not None else "")
        self.add(f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{num(r)}" fill="{fill}"{extra}/>')

    def dot(self, cx, cy, fill, r=4.5) -> None:
        """数据点：外面一圈白边，压在线上也看得清。"""
        self.circle(cx, cy, r, fill, stroke=SURFACE, sw=2)

    def text(self, x, y, s, size=13, fill=INK, anchor="start", weight=None, rotate=None) -> None:
        width = text_width(s, size) * (1.06 if weight else 1)
        left = x if anchor == "start" else x - width if anchor == "end" else x - width / 2
        if rotate is None and (left < 8 or left + width > self.w - 8):
            raise ValueError(f"文字超出了图的范围（{num(left)} 到 {num(left + width)}，图宽 {self.w}）：{s}")
        extra = (f' font-weight="{weight}"' if weight else "") + (
            f' transform="rotate({rotate} {num(x)} {num(y)})"' if rotate is not None else "")
        self.add(f'<text x="{num(x)}" y="{num(y)}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{extra}>{escape(s)}</text>')

    def heading(self, s: str, sub: str = "") -> None:
        self.text(24, 34, s, size=15, weight=600)
        if sub:
            self.text(24, 54, sub, size=12, fill=INK2)

    def note(self, s: str) -> None:
        """图的最下面一行小字，用来写“示意”这类说明。"""
        self.text(24, self.h - 16, s, size=12, fill=INK2)

    def arrow(self, x1, y1, x2, y2, stroke=INK2, sw=1.5, head=7.0) -> None:
        ang = math.atan2(y2 - y1, x2 - x1)
        bx, by = x2 - head * math.cos(ang), y2 - head * math.sin(ang)
        self.line(x1, y1, bx, by, stroke=stroke, sw=sw)
        left = (bx + head * 0.5 * math.sin(ang), by - head * 0.5 * math.cos(ang))
        right = (bx - head * 0.5 * math.sin(ang), by + head * 0.5 * math.cos(ang))
        self.add(f'<polygon points="{num(x2)},{num(y2)} {num(left[0])},{num(left[1])} {num(right[0])},{num(right[1])}" fill="{stroke}"/>')

    def bar_up(self, x, base, w, h, fill) -> None:
        """从基线往上长的柱子：上面是圆角，贴着基线的一头是直角。高度是 0 就不画。"""
        if h <= 0:
            return
        r = min(4.0, h, w / 2)
        top = base - h
        self.path(f"M{num(x)},{num(base)} V{num(top + r)} Q{num(x)},{num(top)} {num(x + r)},{num(top)} "
                  f"H{num(x + w - r)} Q{num(x + w)},{num(top)} {num(x + w)},{num(top + r)} V{num(base)} Z", fill=fill)

    def bar_right(self, x, y, w, h, fill) -> None:
        """从左往右长的横条：右边是圆角。"""
        if w <= 0:
            return
        r = min(4.0, w, h / 2)
        self.path(f"M{num(x)},{num(y)} H{num(x + w - r)} Q{num(x + w)},{num(y)} {num(x + w)},{num(y + r)} "
                  f"V{num(y + h - r)} Q{num(x + w)},{num(y + h)} {num(x + w - r)},{num(y + h)} H{num(x)} Z", fill=fill)

    def legend(self, x, y, entries: list[tuple[str, str, str]]) -> None:
        """图例。每一项是（颜色，形状 box 或 line 或 dot，文字），横着排。"""
        for color, shape, label in entries:
            if shape == "box":
                self.rect(x, y - 10, 12, 12, color, rx=2)
            elif shape == "line":
                self.line(x, y - 4, x + 14, y - 4, stroke=color, sw=2)
            else:
                self.circle(x + 6, y - 4, 4.5, color)
            self.text(x + 20, y, label, size=12, fill=INK2)
            x += 20 + text_width(label, 12) + 24

    def render(self) -> str:
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" '
                f'role="img" font-family=\'{FONT}\'>\n<title>{escape(self.title)}</title>\n<desc>{escape(self.desc)}</desc>\n'
                f'<rect x="0.5" y="0.5" width="{self.w - 1}" height="{self.h - 1}" rx="8" fill="{SURFACE}" stroke="#e5e5e5"/>\n')
        return head + "\n".join(self.items) + "\n</svg>\n"


# ====================================================================== 1.1 温度
def temperature() -> Svg:
    s = Svg(720, 310, "温度怎么改变下一个 token 的概率分布",
            "三组柱状图。T=0.5 时四个候选的概率是 0.88、0.10、0.02、0.00；T=1 时是 0.65、0.22、0.09、0.04；"
            "T=1.5 时是 0.52、0.25、0.14、0.08。温度越低越集中，越高越分散。")
    s.heading("温度怎么改变下一个 token 的概率分布", "同一组分数，除以不同的 T 再做 softmax")
    tokens = ["好", "不错", "热", "糟"]
    panels = [("T = 0.5", "更集中", [0.88, 0.10, 0.02, 0.00]), ("T = 1", "不调整", [0.65, 0.22, 0.09, 0.04]),
              ("T = 1.5", "更分散", [0.52, 0.25, 0.14, 0.08])]
    top, base, left, width = 100, 250, 70, 180
    for tick in (0, 0.25, 0.5, 0.75, 1.0):
        y = base - (base - top) * tick
        s.line(left - 6, y, left + 3 * width + 2 * 40, y, stroke=AXIS if tick == 0 else GRID)
        s.text(left - 12, y + 4, f"{tick:g}", size=12, fill=INK2, anchor="end")
    for i, (name, hint, values) in enumerate(panels):
        x0 = left + i * (width + 40)
        s.text(x0 + width / 2, 84, f"{name}：{hint}", size=13, weight=600, anchor="middle")
        for j, (token, value) in enumerate(zip(tokens, values)):
            cx = x0 + (j + 0.5) * width / 4
            h = (base - top) * value
            s.bar_up(cx - 11, base, 22, h, BLUE)
            s.text(cx, base - h - 6, f"{value:.2f}", size=12, anchor="middle")
            s.text(cx, base + 19, token, size=13, fill=INK2, anchor="middle")
    s.text(24, 292, "横轴是候选的下一个 token，纵轴是它被选中的概率", size=12, fill=INK2)
    return s


# ====================================================================== 1.2 注意力
def attention() -> Svg:
    s = Svg(720, 300, "“它”把注意力分给三个 token 的比例",
            "“它”对“猫”的注意力权重是 0.576，对“坐”是 0.140，对自己是 0.284。线越粗，权重越大。"
            "按这三个权重把三个向量加起来，得到“它”的新向量 [1.436, 0.140]。")
    s.heading("“它”把注意力分给三个 token 的比例", "线越粗，权重越大。三个权重加起来等于 1")
    tops = [(190, "猫", "[2, 0]", 0.576), (360, "坐", "[0, 1]", 0.140), (530, "它", "[1, 0]", 0.284)]
    for cx, token, vec, weight in tops:
        s.path(f"M360,214 C360,170 {cx},170 {cx},128", stroke=BLUE, sw=max(1.5, weight * 16), opacity=0.85)
    for cx, token, vec, weight in tops:
        s.rect(cx - 52, 84, 104, 44, SOFT, rx=6)
        s.text(cx - 16, 112, token, size=16, weight=600, anchor="middle")
        s.text(cx + 20, 111, vec, size=12, fill=INK2, anchor="middle")
        lx = cx + (-34 if cx < 360 else 34 if cx > 360 else 30)
        s.text(lx, 166, f"{weight:.3f}", size=13, weight=600, anchor="middle")
    s.rect(308, 214, 104, 40, SURFACE, rx=6, stroke=BLUE, sw=1.5)
    s.text(360, 240, "它", size=16, weight=600, anchor="middle")
    s.text(424, 239, "正在算这个 token 的新向量", size=12, fill=INK2)
    s.text(24, 282, "新向量 = 0.576 × [2, 0] + 0.140 × [0, 1] + 0.284 × [1, 0] = [1.436, 0.140]，一大半来自“猫”", size=12, fill=INK2)
    return s


def causal_mask() -> Svg:
    s = Svg(720, 300, "因果掩码：每个位置只能看到自己和前面",
            "一个 4 行 4 列的表。第 1 个位置只能看第 1 个；第 2 个能看前 2 个；第 3 个能看前 3 个；第 4 个能看全部 4 个。"
            "右上角的 6 格是不能看的，分数被设成负无穷。")
    s.heading("因果掩码：每个位置只能看到自己和前面", "右上角的格子在 softmax 之前被设成负无穷，权重变成 0")
    x0, y0, cw, ch = 250, 112, 84, 38
    s.text(x0 + 2 * cw, 86, "能看到的位置", size=12, fill=INK2, anchor="middle")
    s.text(96, y0 + 2 * ch + 4, "当前位置", size=12, fill=INK2, anchor="middle")
    for i in range(4):
        s.text(x0 + (i + 0.5) * cw, y0 - 8, f"第 {i + 1} 个", size=12, fill=INK2, anchor="middle")
        s.text(x0 - 12, y0 + (i + 0.5) * ch + 4, f"第 {i + 1} 个", size=12, fill=INK2, anchor="end")
        for j in range(4):
            ok = j <= i
            s.rect(x0 + j * cw + 1, y0 + i * ch + 1, cw - 2, ch - 2, BLUE_100 if ok else SOFT, rx=4)
            s.text(x0 + (j + 0.5) * cw, y0 + (i + 0.5) * ch + 5, "能看" if ok else "不能看", size=13,
                   fill=INK if ok else INK2, anchor="middle")
    s.text(24, 284, "第 3 个位置只能用前 3 个 token 去预测第 4 个。要是看得到后面，训练时就是在抄答案", size=12, fill=INK2)
    return s


def prefix_cache() -> Svg:
    s = Svg(720, 330, "提示词缓存为什么要求前缀完全一致",
            "三次请求。第一次：系统提示词、工具定义、资料、问题全部要计算。第二次：前三段和上次一模一样，命中缓存，只有问题要算。"
            "第三次：开头多了一个时间戳，从第一个 token 就不一样，后面全部要重新计算。")
    s.heading("提示词缓存为什么要求前缀完全一致", "每个位置的计算结果都依赖它前面的所有 token，所以只能从头开始、连续地复用")
    blocks = [("系统提示词", 90), ("工具定义", 76), ("资料", 100), ("问题", 54)]
    rows = [
        (96, "第一次请求", [], [False] * 4, "全部要算，算完存进缓存"),
        (166, "第二次：换了个问题", [], [True, True, True, False], "前三段没变，命中缓存"),
        (236, "第三次：开头加了时间", [("时间", 46)], [False] * 5, "开头变了，全部重算"),
    ]
    for y, label, extra, cached, remark in rows:
        s.text(24, y + 23, label, size=13)
        x = 176
        for (name, width), hit in zip(extra + blocks, cached):
            new = bool(extra) and name == "时间"
            s.rect(x, y, width, 36, BLUE_100 if hit else SOFT, rx=4, stroke=ORANGE if new else None, sw=2)
            s.text(x + width / 2, y + 23, name, size=13, anchor="middle")
            x += width + 3
        s.text(x + 10, y + 23, remark, size=12, fill=INK2)
    s.legend(176, 304, [(BLUE_100, "box", "命中缓存：不用重算，按很低的价格计费"), (SOFT, "box", "要计算：按正常的价格计费")])
    return s


# ====================================================================== 1.3 LoRA
def lora() -> Svg:
    s = Svg(720, 352, "LoRA：冻结原来的大矩阵，只训练旁边两个小矩阵",
            "原始权重 W 是 4096 乘 4096 的矩阵，有 1678 万个参数，冻结不训练。旁边加两个小矩阵：B 是 4096 乘 8，A 是 8 乘 4096，"
            "一共 6.6 万个参数，不到原来的 0.4%，只训练这两个。输出是 W 和 B 乘 A 的和。")
    s.heading("LoRA：冻结原来的大矩阵，只训练旁边两个小矩阵", "d = k = 4096，r = 8 时的参数量")
    s.rect(70, 92, 170, 170, SOFT, rx=4, stroke=AXIS)
    s.text(155, 166, "W", size=22, weight=600, anchor="middle")
    s.text(155, 190, "4096 × 4096", size=13, anchor="middle")
    s.text(155, 210, "冻结，不训练", size=12, fill=INK2, anchor="middle")
    s.text(155, 284, "1678 万个参数", size=13, anchor="middle")
    s.text(282, 186, "+", size=28, fill=INK2, anchor="middle")
    s.rect(330, 92, 22, 170, BLUE_150, rx=3, stroke=BLUE)
    s.text(341, 284, "B", size=14, weight=600, anchor="middle")
    s.text(341, 302, "4096 × 8", size=12, fill=INK2, anchor="middle")
    s.text(382, 186, "×", size=22, fill=INK2, anchor="middle")
    s.rect(412, 166, 170, 22, BLUE_150, rx=3, stroke=BLUE)
    s.text(497, 212, "A", size=14, weight=600, anchor="middle")
    s.text(497, 230, "8 × 4096", size=12, fill=INK2, anchor="middle")
    s.text(412, 110, "只训练这两个", size=13, weight=600)
    s.text(412, 130, "6.6 万个参数，不到 W 的 0.4%", size=13)
    s.text(606, 181, "B 初始全是 0，", size=12, fill=INK2)
    s.text(606, 199, "A 是随机值", size=12, fill=INK2)
    s.note("示意：r = 8 的时候，B 和 A 比图上画的还要细 50 倍。")
    return s


# ====================================================================== 1.4 向量空间
def vector_space() -> Svg:
    s = Svg(720, 360, "意思相近的句子，向量的方向也相近",
            "四个从同一个点出发的箭头。“怎么重置登录密码？”和“忘记密码了该怎么办”几乎重合，夹角很小，余弦接近 1；"
            "“如何修改收货地址”偏开一些；“今天天气真好”几乎垂直，余弦接近 0。")
    s.heading("意思相近的句子，向量的方向也相近", "余弦相似度量的是两个箭头的夹角：夹角越小，余弦越接近 1")
    ox, oy, length = 300, 316, 210

    def tip(deg: float, scale: float = 1.0) -> tuple[float, float]:
        return ox + length * scale * math.cos(math.radians(deg)), oy - length * scale * math.sin(math.radians(deg))

    others = [(22, "忘记密码了该怎么办", "start", 10, 6), (68, "如何修改收货地址", "start", 8, -6), (118, "今天天气真好", "end", -8, -8)]
    for deg, label, anchor, dx, dy in others:
        x, y = tip(deg)
        s.arrow(ox, oy, x, y, stroke="#9c9c9c", sw=2, head=9)
        s.text(x + dx, y + dy, label, size=13, anchor=anchor)
    qx, qy = tip(34)
    s.arrow(ox, oy, qx, qy, stroke=BLUE, sw=2.5, head=10)
    s.text(qx + 10, qy - 4, "怎么重置登录密码？", size=13, weight=600)

    def arc(a: float, b: float, radius: float) -> None:
        x1, y1 = ox + radius * math.cos(math.radians(a)), oy - radius * math.sin(math.radians(a))
        x2, y2 = ox + radius * math.cos(math.radians(b)), oy - radius * math.sin(math.radians(b))
        s.path(f"M{num(x1)},{num(y1)} A{radius},{radius} 0 0 0 {num(x2)},{num(y2)}", stroke=INK2, sw=1.2)

    arc(22, 34, 110)
    s.line(401, 268, 414, 279, stroke=INK2, sw=1)
    s.text(418, 290, "夹角小：相似度高", size=12, fill=INK2)
    arc(34, 118, 60)
    s.text(246, 268, "夹角大：相似度低", size=12, fill=INK2, anchor="end")
    s.circle(ox, oy, 3, INK2)
    s.note("示意：真实的向量有上千维，画不出来，这里压成了二维。箭头的方向是随手摆的。")
    return s


# ====================================================================== 1.5 上下文窗口
def context_window() -> Svg:
    s = Svg(720, 250, "一次请求里，哪些东西在占用上下文窗口",
            "一条横条分成七段：系统提示词、工具定义、对话历史、检索到的资料、工具返回的结果、思考内容、给输出留的空间。"
            "前五段是输入，后两段是输出，加起来不能超过窗口的上限。")
    s.heading("一次请求里，哪些东西在占用上下文窗口", "输入和输出加起来不能超过窗口的上限")
    parts = [("系统提示词", 80, "几百到几千", True), ("工具定义", 80, "每个 100 到 500", True), ("对话历史", 110, "每一轮都在涨", True),
             ("检索到的资料", 100, "每段几百，乘条数", True), ("工具返回的结果", 110, "一次可能上万", True),
             ("思考内容", 60, "可能比回答长", False), ("给输出留的空间", 100, "由 max_tokens 定", False)]
    x, y = 40, 104
    split = 0
    for name, width, size, is_input in parts:
        s.rect(x + 1, y, width - 2, 44, BLUE_100 if is_input else SOFT, rx=4)
        s.text(x + width / 2, y + 27, name, size=12 if text_width(name, 13) > width - 10 else 13, anchor="middle")
        s.text(x + width / 2, y + 64, size, size=11, fill=INK2, anchor="middle")
        x += width
        if is_input:
            split = x
    for a, b, label in ((40, split, "输入"), (split, 680, "输出")):
        s.line(a + 4, 90, b - 4, 90, stroke=AXIS, sw=1.5)
        s.line(a + 4, 90, a + 4, 96, stroke=AXIS, sw=1.5)
        s.line(b - 4, 90, b - 4, 96, stroke=AXIS, sw=1.5)
        s.text((a + b) / 2, 82, label, size=12, fill=INK2, anchor="middle")
    s.text(40, 200, "横条下面的小字是每一段大概的 token 数", size=12, fill=INK2)
    s.note("示意：每一段的宽度是随手画的，实际的比例每次请求都不一样。")
    return s


def lost_in_middle() -> Svg:
    s = Svg(720, 290, "中间丢失：放在上下文中间的内容最容易被忽略",
            "一条两头高、中间低的曲线。关键信息放在上下文的开头或者结尾时，模型用上它的可能性高；放在中间时最低。")
    s.heading("中间丢失：放在上下文中间的内容最容易被忽略", "模型对开头和结尾的内容利用得最好")
    left, right, top, base = 110, 660, 86, 222
    s.line(left, base, right, base, stroke=AXIS)
    s.line(left, top - 6, left, base, stroke=AXIS)
    s.path(f"M{left + 14},{top + 8} C{left + 190},{base + 14} {right - 200},{base + 14} {right - 14},{top + 26}", stroke=BLUE, sw=2)
    s.text(left - 12, top + 10, "高", size=12, fill=INK2, anchor="end")
    s.text(left - 12, base - 4, "低", size=12, fill=INK2, anchor="end")
    s.text(40, (top + base) / 2, "模型用上它的可能性", size=12, fill=INK2, anchor="middle", rotate=-90)
    for x, label in ((left + 14, "开头"), ((left + right) / 2, "中间"), (right - 14, "结尾")):
        s.text(x, base + 20, label, size=12, fill=INK2, anchor="middle")
    s.text((left + right) / 2, base + 40, "关键信息放在上下文的什么位置", size=12, fill=INK2, anchor="middle")
    s.text((left + right) / 2, base - 66, "放在这里，模型可能视而不见", size=12, anchor="middle")
    s.line((left + right) / 2, base - 59, (left + right) / 2, base - 26, stroke=INK2, sw=1)
    s.note("示意图，没有刻度，只表示趋势。")
    return s


class Plot:
    """一块带坐标轴的画图区：负责把数据换算成位置，画网格线和刻度。"""

    def __init__(self, s: Svg, left, top, right, base, xmin, xmax, ymin, ymax) -> None:
        self.s, self.left, self.top, self.right, self.base = s, left, top, right, base
        self.xmin, self.xmax, self.ymin, self.ymax = xmin, xmax, ymin, ymax

    def x(self, v: float) -> float:
        return self.left + (self.right - self.left) * (v - self.xmin) / (self.xmax - self.xmin)

    def y(self, v: float) -> float:
        return self.base - (self.base - self.top) * (v - self.ymin) / (self.ymax - self.ymin)

    def grid_y(self, ticks: list[tuple[float, str]]) -> None:
        for value, label in ticks:
            self.s.line(self.left, self.y(value), self.right, self.y(value), stroke=AXIS if value == self.ymin else GRID)
            self.s.text(self.left - 10, self.y(value) + 4, label, size=12, fill=INK2, anchor="end")

    def ticks_x(self, ticks: list[tuple[float, str]], title: str = "") -> None:
        for value, label in ticks:
            self.s.text(self.x(value), self.base + 19, label, size=12, fill=INK2, anchor="middle")
        if title:
            self.s.text((self.left + self.right) / 2, self.base + 40, title, size=12, fill=INK2, anchor="middle")

    def curve(self, points: list[tuple[float, float]], color: str) -> None:
        self.s.polyline([(self.x(a), self.y(b)) for a, b in points], color, sw=2)


# ====================================================================== 3.2 切分
def chunk_overlap() -> Svg:
    s = Svg(720, 320, "相邻的片段重叠一段，压在边界上的句子才不会被切断",
            "一段原文被切成四个片段，相邻的两个片段有一段内容是重复的。一句恰好压在片段 1 末尾的话，在片段 1 里被切断，"
            "在片段 2 里因为有重叠而保持完整。")
    s.heading("相邻的片段重叠一段，压在边界上的句子才不会被切断", "重叠通常取片段长度的 10% 到 20%")
    left, size, lap = 150, 180, 36
    s.text(24, 112, "原文", size=13)
    s.rect(left, 96, 520, 22, SOFT, rx=4)
    sentence = (310, 352)
    starts = [left + i * (size - lap) for i in range(4)]
    for i, start in enumerate(starts):
        y = 140 + i * 32
        end = min(start + size, left + 520)
        s.text(24, y + 16, f"片段 {i + 1}", size=13)
        s.rect(start, y, end - start, 22, BLUE_100, rx=4)
        if i > 0:
            s.rect(start, y, lap, 22, BLUE_250, rx=4)
        if i < 3:
            s.rect(end - lap, y, lap, 22, BLUE_250, rx=4)
    s.rect(sentence[0], 96, sentence[1] - sentence[0], 22, "none", rx=3, stroke=ORANGE, sw=2)
    s.rect(sentence[0], 140, starts[0] + size - sentence[0], 22, "none", rx=3, stroke=ORANGE, sw=2)
    s.rect(sentence[0], 172, sentence[1] - sentence[0], 22, "none", rx=3, stroke=ORANGE, sw=2)
    s.text(starts[0] + size + 12, 156, "这句话在片段 1 里只有前半句", size=12, fill=INK2)
    s.text(starts[1] + size + 12, 188, "在片段 2 里是完整的", size=12, fill=INK2)
    s.rect(150, 286, 12, 12, BLUE_250, rx=2)
    s.text(170, 296, "重叠的部分：前后两个片段里都有", size=12, fill=INK2)
    s.rect(392, 286, 12, 12, "none", rx=2, stroke=ORANGE, sw=2)
    s.text(412, 296, "恰好压在边界上的一句话", size=12, fill=INK2)
    return s


# ====================================================================== 3.3 两种索引
def ivf() -> Svg:
    s = Svg(720, 466, "IVF：只在离问题最近的簇里找，所以可能漏",
            "五个簇的散点图。问题的向量落在两个簇之间。按簇中心算，离它最近的是上面那个簇，于是只在那个簇里找；"
            "但真正离它最近的一个向量在左下角隔壁的簇里，那个簇没被选中，这个向量就漏掉了。")
    s.heading("IVF：只在离问题最近的簇里找，所以可能漏", "nprobe = 1：只搜簇中心离问题最近的那一个簇")
    rng = random.Random(11)
    centers = [(150, 186), (360, 168), (565, 191), (235, 336), (485, 341)]
    query, stray = (352, 254), (318, 280)

    def dist(a, b) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    clusters: list[list[tuple[float, float]]] = []
    for i, (cx, cy) in enumerate(centers):
        pts = []
        while len(pts) < 13:
            pt = (rng.gauss(cx, 27), rng.gauss(cy, 24))
            if dist(pt, query) < 62 or min(range(5), key=lambda k: dist(pt, centers[k])) != i or not 140 < pt[1] < 396:
                continue
            if all(dist(pt, other) > 11 for other in pts):
                pts.append(pt)
        clusters.append(pts)
    clusters[3].append(stray)
    centroids = [(sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) for pts in clusters]
    probed = min(range(5), key=lambda k: dist(query, centroids[k]))
    nearest = min(((dist(query, pt), i) for i, pts in enumerate(clusters) for pt in pts))
    # 图要说的事必须是真的：选中的是簇 1，而离问题最近的向量在簇 3 里，并且它确实归簇 3
    assert probed == 1 and nearest[1] == 3 and min(range(5), key=lambda k: dist(stray, centroids[k])) == 3

    radius = max(dist(pt, centroids[probed]) for pt in clusters[probed]) + 14
    s.circle(*centroids[probed], radius, BLUE, opacity=0.08)
    for i, pts in enumerate(clusters):
        for pt in pts:
            s.dot(pt[0], pt[1], BLUE if i == probed else MUTED, r=4.5)
        cx, cy = centroids[i]
        s.line(cx - 6, cy, cx + 6, cy, stroke=INK, sw=1.8)
        s.line(cx, cy - 6, cx, cy + 6, stroke=INK, sw=1.8)
    s.circle(stray[0], stray[1], 8.5, "none", stroke=ORANGE, sw=2)
    s.dot(query[0], query[1], ORANGE, r=6)
    s.text(query[0] + 13, query[1] + 4, "问题的向量", size=13, weight=600)
    s.text(centroids[probed][0] + radius * 0.72 + 8, centroids[probed][1] - radius * 0.72, "只在这个簇里找", size=12, fill=INK2)
    s.line(stray[0], stray[1] + 10, stray[0], 404, stroke=INK2, sw=1)
    s.text(stray[0], 420, "真正最近的是它，可它在隔壁的簇里，那个簇没被选中", size=12, anchor="middle")
    s.legend(150, 448, [(BLUE, "dot", "选中的簇里的向量"), (MUTED, "dot", "其他簇里的向量")])
    s.line(444, 444, 456, 444, stroke=INK, sw=1.8)
    s.line(450, 438, 450, 450, stroke=INK, sw=1.8)
    s.text(464, 448, "簇中心", size=12, fill=INK2)
    s.text(560, 448, "示意：点是随机摆的", size=12, fill=INK2)
    return s


def hnsw() -> Svg:
    s = Svg(720, 510, "HNSW：从最上面一层进去，一层层往下找",
            "三层图叠在一起。最上面的第 2 层只有两个节点，一步跨得很远；第 1 层节点多一些；第 0 层有全部的节点。"
            "搜索从第 2 层的入口出发，走到离问题更近的邻居，没有更近的了就下到下一层接着走，"
            "每层各走了一步，最后在第 0 层停在离问题最近的节点上。")
    s.heading("HNSW：从最上面一层进去，一层层往下找", "每一层都往离问题更近的邻居走，走不动了就下一层")
    # 节点在平面上的位置：u 是左右，v 是前后，都在 0 到 1 之间。平面按宽 400、深 200 算，图上是斜着压扁了画的
    nodes = [(0.06, 0.40), (0.16, 0.80), (0.26, 0.22), (0.36, 0.66), (0.46, 0.28), (0.54, 0.76),
             (0.60, 0.42), (0.72, 0.82), (0.80, 0.50), (0.88, 0.84), (0.92, 0.26), (0.70, 0.14)]
    query = (0.985, 0.50)
    layers = [   # 从上往下：纵坐标，名字，说明，这一层的边
        (96, "第 2 层", "节点很少，一步跨得很远", [(0, 6)]),
        (226, "第 1 层", "节点多一些", [(0, 2), (2, 5), (2, 6), (5, 6), (6, 8), (6, 11), (8, 11)]),
        (356, "第 0 层", "全部的节点", [(0, 1), (0, 2), (1, 3), (2, 3), (2, 4), (3, 5), (4, 5), (4, 6), (4, 11), (5, 6), (5, 7),
                                   (6, 7), (6, 8), (6, 11), (7, 8), (7, 9), (8, 9), (8, 10), (9, 10), (10, 11)]),
    ]

    def far(index: int) -> float:
        (u, v), (qu, qv) = nodes[index], query
        return math.hypot((u - qu) * 400, (v - qv) * 200)

    walks, here = [], 0          # 每一层走过的节点。贪心：总是去离问题最近的邻居，没有更近的就停
    for top, name, hint, edges in layers:
        trail = [here]
        while True:
            near = [b if a == here else a for a, b in edges if here in (a, b)]
            best = min(near, key=far, default=here)
            if far(best) >= far(here):
                break
            here = best
            trail.append(here)
        walks.append(trail)
    # 图要说的事必须是真的：按贪心的规则走出来确实是这条路，终点也确实是所有节点里离问题最近的
    assert walks == [[0, 6], [6, 8], [8, 10]] and here == min(range(len(nodes)), key=far)

    def pos(u: float, v: float, top: float) -> tuple[float, float]:
        return 216 + u * 400 + (1 - v) * 44, top + v * 72

    for (top, name, hint, edges), trail in zip(layers, walks):
        corners = [(216 + 44 - 14, top - 10), (216 + 400 + 44 + 14, top - 10), (216 + 400 + 14, top + 82), (216 - 14, top + 82)]
        s.path("M" + " L".join(f"{num(x)},{num(y)}" for x, y in corners) + " Z", fill="#f7f7f7", stroke=GRID, sw=1)
        s.text(24, top + 30, name, size=13, weight=600)
        s.text(24, top + 50, hint, size=12, fill=INK2)
        steps = set(zip(trail, trail[1:]))
        for a, b in edges:
            if (a, b) not in steps and (b, a) not in steps:
                s.line(*pos(*nodes[a], top), *pos(*nodes[b], top), stroke=AXIS, sw=1.2)
    for upper, lower, trail in zip(layers, layers[1:], walks):
        (x1, y1), (x2, y2) = pos(*nodes[trail[-1]], upper[0]), pos(*nodes[trail[-1]], lower[0])
        s.line(x1, y1 + 8, x2, y2 - 8, stroke=INK2, sw=1.5, dash="6 4")
    for (top, name, hint, edges), trail in zip(layers, walks):
        for a, b in zip(trail, trail[1:]):
            (x1, y1), (x2, y2) = pos(*nodes[a], top), pos(*nodes[b], top)
            ang = math.atan2(y2 - y1, x2 - x1)
            s.arrow(x1 + 7 * math.cos(ang), y1 + 7 * math.sin(ang), x2 - 8 * math.cos(ang), y2 - 8 * math.sin(ang),
                    stroke=BLUE, sw=2.2, head=9)
        for index in sorted({n for edge in edges for n in edge}):
            x, y = pos(*nodes[index], top)
            if index in trail:
                s.circle(x, y, 5.5, BLUE, stroke=SURFACE, sw=2)
            else:
                s.circle(x, y, 4.5, SURFACE, stroke=INK2, sw=1.5)
        s.dot(*pos(*query, top), ORANGE, r=6)
    ex, ey = pos(*nodes[0], layers[0][0])
    s.text(ex, ey - 13, "入口", size=12, anchor="middle")
    qx, qy = pos(*query, layers[0][0])
    s.text(qx - 12, qy + 4, "问题的向量", size=13, weight=600, anchor="end")
    dx, dy = pos(*nodes[6], layers[0][0])
    s.text(dx - 10, 206, "没有更近的邻居了，下一层", size=12, fill=INK2, anchor="end")
    nx, ny = pos(*nodes[10], layers[2][0])
    s.text(nx - 44, 334, "离问题最近的节点", size=12)
    s.line(nx, 339, nx, ny - 9, stroke=INK2, sw=1)
    s.legend(216, 468, [(BLUE, "line", "搜索走过的路"), (ORANGE, "dot", "问题的向量：每一层里都在同一个位置")])
    s.note("示意：节点的位置是随手摆的。")
    return s


# ====================================================================== 4.2 压缩
def compaction() -> Svg:
    s = Svg(720, 340, "压缩让上下文不再一直涨",
            "折线图。不压缩时，上下文从第 1 轮的 2000 个 token 每轮增加 1500，到第 30 轮是 45500。"
            "超过 2 万就压缩时，第 14 轮和第 24 轮各压缩一次，每次回落到 6000，之后再慢慢涨。")
    s.heading("压缩让上下文不再一直涨", "纵轴是上下文里的 token 数，横轴是对话的轮次")
    plot = Plot(s, 76, 92, 560, 262, 1, 30, 0, 50_000)
    plot.grid_y([(v, "0" if v == 0 else f"{v // 1000}K") for v in range(0, 50_001, 10_000)])
    plot.ticks_x([(v, str(v)) for v in (1, 5, 10, 15, 20, 25, 30)], "第几轮")
    plain = [(t, 2000 + 1500 * (t - 1)) for t in range(1, 31)]
    packed, size = [], 2000
    for t in range(1, 31):
        if t > 1:
            size += 1500
        packed.append((t, size))
        if size > 20_000:
            size = 6000
            packed.append((t, size))
    s.line(plot.left, plot.y(20_000), plot.right, plot.y(20_000), stroke=INK2, sw=1.5, dash="6 4")
    s.text(plot.left + 8, plot.y(20_000) - 7, "超过 2 万就压缩", size=12, fill=INK2)
    plot.curve(plain, MUTED)
    plot.curve(packed, BLUE)
    s.dot(plot.x(30), plot.y(plain[-1][1]), MUTED)
    s.dot(plot.x(30), plot.y(packed[-1][1]), BLUE)
    s.text(plot.x(30) + 12, plot.y(plain[-1][1]) + 4, "不压缩：一直涨", size=12)
    s.text(plot.x(30) + 12, plot.y(packed[-1][1]) + 4, "压缩：涨到阈值就回落", size=12)
    s.note("示意：按每轮增加 1500 个 token、超过 2 万就把较早的消息换成摘要（剩 6000）画的，不是实测数据。")
    return s


# ====================================================================== 4.6 可靠性和安全
def error_accumulation() -> Svg:
    s = Svg(720, 340, "每一步都可能出错，步数一多就很难全对",
            "三条下降的曲线，纵轴是整个任务成功的概率，横轴是步数。每步成功率 99% 时，30 步之后是 74%；"
            "每步 95% 时，20 步之后是 36%，30 步之后是 21%；每步 90% 时，30 步之后只剩 4%。")
    s.heading("每一步都可能出错，步数一多就很难全对", "整个任务成功的概率 = 每一步的成功率，连乘上步数那么多次")
    plot = Plot(s, 76, 92, 560, 262, 1, 30, 0, 1)
    plot.grid_y([(v / 4, f"{v * 25}%") for v in range(5)])
    plot.ticks_x([(v, str(v)) for v in (1, 5, 10, 15, 20, 25, 30)], "任务要走的步数")
    for p, color in ((0.99, BLUE), (0.95, ORANGE), (0.90, AQUA)):
        plot.curve([(n, p ** n) for n in range(1, 31)], color)
        s.dot(plot.x(30), plot.y(p ** 30), color)
        s.text(plot.x(30) + 12, plot.y(p ** 30) + 4, f"每步 {p:.0%}：还剩 {p ** 30:.0%}", size=12)
    s.dot(plot.x(20), plot.y(0.95 ** 20), ORANGE, r=5.5)
    s.text(plot.x(20) + 10, plot.y(0.95 ** 20) - 10, "每步 95%，走 20 步：36%", size=12, weight=600)
    return s


def rule_of_two() -> Svg:
    s = Svg(720, 500, "Rule of Two：三项最多同时占两项",
            "三个互相重叠的圆。A 是处理不可信的输入，B 是访问敏感系统或私有数据，C 是改变状态或对外通信。"
            "A 和 B 重叠的例子是旅行助手，A 和 C 是网页浏览助手，B 和 C 是内部的编码 Agent。三个圆都重叠的中间那一块，必须有人监督。")
    s.heading("Rule of Two：三项最多同时占两项", "三项都占的时候，不能让 Agent 自主完成")
    r = 96
    a, b, c = (296, 204), (424, 204), (360, 314)
    for center in (a, b, c):
        s.circle(center[0], center[1], r, BLUE, opacity=0.07)

    def meet(p, q, inside):
        """两个圆的两个交点里，落在第三个圆里面的那一个。"""
        d = math.hypot(q[0] - p[0], q[1] - p[1])
        h = math.sqrt(r * r - d * d / 4)
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        ux, uy = (q[1] - p[1]) / d, -(q[0] - p[0]) / d
        cands = [(mx + ux * h, my + uy * h), (mx - ux * h, my - uy * h)]
        return min(cands, key=lambda pt: math.hypot(pt[0] - inside[0], pt[1] - inside[1]))

    p_ab, p_ac, p_bc = meet(a, b, c), meet(a, c, b), meet(b, c, a)
    s.path(f"M{num(p_bc[0])},{num(p_bc[1])} A{r},{r} 0 0 1 {num(p_ac[0])},{num(p_ac[1])} "
           f"A{r},{r} 0 0 1 {num(p_ab[0])},{num(p_ab[1])} A{r},{r} 0 0 1 {num(p_bc[0])},{num(p_bc[1])} Z",
           fill=CRITICAL, opacity=0.22)
    for center in (a, b, c):
        s.circle(center[0], center[1], r, "none", stroke=INK2, sw=1.5)
    core = ((p_ab[0] + p_ac[0] + p_bc[0]) / 3, (p_ab[1] + p_ac[1] + p_bc[1]) / 3)
    s.circle(core[0], core[1] - 2, 11, CRITICAL)
    s.text(core[0], core[1] + 3.5, "!", size=15, fill="#ffffff", anchor="middle", weight=700)
    s.text(a[0] - 44, a[1] - 18, "A", size=20, weight=600, anchor="middle")
    s.text(b[0] + 44, b[1] - 18, "B", size=20, weight=600, anchor="middle")
    s.text(c[0], c[1] + 58, "C", size=20, weight=600, anchor="middle")
    s.line(360, 166, 360, 100, stroke=INK2, sw=1)
    s.text(360, 92, "A + B：旅行助手。订票、付款要人确认", size=12, anchor="middle")
    s.line(308, 272, 200, 304, stroke=INK2, sw=1)
    s.text(194, 302, "A + C：网页浏览助手。", size=12, anchor="end")
    s.text(194, 320, "在没有私有数据的沙箱里运行", size=12, anchor="end")
    s.line(412, 272, 520, 304, stroke=INK2, sw=1)
    s.text(526, 302, "B + C：内部的编码 Agent。", size=12)
    s.text(526, 320, "只让可信来源的内容进来", size=12)
    s.line(core[0] + 13, core[1] - 3, 560, 226, stroke=INK2, sw=1)
    s.text(566, 224, "三项都占：", size=12, weight=600)
    s.text(566, 242, "关键操作必须有人确认", size=12)
    for i, (letter, meaning, examples) in enumerate((("A", "处理不可信的输入", "网页、邮件、别人给的文件"),
                                                   ("B", "访问敏感系统或私有数据", "用户的资料、生产系统"),
                                                   ("C", "改变状态或对外通信", "下单、删数据、发消息"))):
        y = 440 + i * 20
        s.text(176, y, letter, size=13, weight=600)
        s.text(198, y, meaning, size=13)
        s.text(198 + text_width(meaning, 13) + 12, y, examples, size=12, fill=INK2)
    return s


# ====================================================================== 5.1 评估
def pass_k() -> Svg:
    s = Svg(720, 340, "同一个系统，“至少成功一次”和“每次都成功”差得很远",
            "两条曲线，单次成功率是 75%。pass@k 是 k 次里至少成功一次的概率，随 k 上升，k 等于 3 时是 98%。"
            "pass^k 是 k 次全部成功的概率，随 k 下降，k 等于 3 时是 42%，k 等于 10 时只有 6%。")
    s.heading("同一个系统，“至少成功一次”和“每次都成功”差得很远", "单次成功率 75% 的任务，重复跑 k 次")
    plot = Plot(s, 76, 92, 520, 262, 1, 10, 0, 1)
    plot.grid_y([(v / 4, f"{v * 25}%") for v in range(5)])
    plot.ticks_x([(v, str(v)) for v in range(1, 11)], "重复跑的次数 k")
    at_least = [(k, 1 - 0.25 ** k) for k in range(1, 11)]
    every = [(k, 0.75 ** k) for k in range(1, 11)]
    plot.curve(at_least, BLUE)
    plot.curve(every, ORANGE)
    s.dot(plot.x(10), plot.y(at_least[-1][1]), BLUE)
    s.dot(plot.x(10), plot.y(every[-1][1]), ORANGE)
    s.text(plot.x(10) + 12, plot.y(at_least[-1][1]) + 4, "pass@k：至少成功一次", size=12)
    s.text(plot.x(10) + 12, plot.y(every[-1][1]) + 4, "pass^k：每次都成功", size=12)
    s.dot(plot.x(3), plot.y(at_least[2][1]), BLUE, r=5.5)
    s.dot(plot.x(3), plot.y(every[2][1]), ORANGE, r=5.5)
    s.text(plot.x(3) + 10, plot.y(at_least[2][1]) + 20, "k = 3：98%", size=12, weight=600)
    s.text(plot.x(3) + 10, plot.y(every[2][1]) - 10, "k = 3：42%", size=12, weight=600)
    return s


def confidence_interval() -> Svg:
    s = Svg(720, 300, "用例太少的时候，几个点的差别说明不了什么",
            "三条横向的区间，都以 80% 为中心。50 条用例时区间是正负 11%，100 条时是正负 8%，400 条时是正负 4%。"
            "一条竖线标出改完之后的 84%：它落在前两个区间里面，只在 400 条用例时才刚好落到区间外面。")
    s.heading("用例太少的时候，几个点的差别说明不了什么", "通过率 80% 时的 95% 置信区间。新的结果落在区间里面，就不能说变好了")
    plot = Plot(s, 190, 96, 660, 232, 60, 100, 0, 1)
    for v in (60, 70, 80, 90, 100):
        s.line(plot.x(v), plot.top, plot.x(v), plot.base, stroke=GRID)
        s.text(plot.x(v), plot.base + 19, f"{v}%", size=12, fill=INK2, anchor="middle")
    s.text((plot.left + plot.right) / 2, plot.base + 40, "通过率", size=12, fill=INK2, anchor="middle")
    s.line(plot.x(84), plot.top - 6, plot.x(84), plot.base, stroke=INK2, sw=1.5, dash="6 4")
    s.text(plot.x(84) + 8, plot.top + 2, "改完之后：84%", size=12)
    for i, n in enumerate((50, 100, 400)):
        y = 128 + i * 38
        half = 1.96 * math.sqrt(0.8 * 0.2 / n) * 100
        s.text(24, y + 4, f"{n} 条用例", size=13)
        s.text(plot.left - 12, y + 4, f"±{half:.0f}%", size=12, fill=INK2, anchor="end")
        s.line(plot.x(80 - half), y, plot.x(80 + half), y, stroke=BLUE, sw=2)
        for edge in (80 - half, 80 + half):
            s.line(plot.x(edge), y - 6, plot.x(edge), y + 6, stroke=BLUE, sw=2)
        s.dot(plot.x(80), y, BLUE, r=5)
    return s


# ====================================================================== 5.2 追踪
def trace_waterfall() -> Svg:
    s = Svg(720, 350, "一次 RAG 问答的 trace：时间花在哪一步",
            "瀑布图，一行是一个 span，一共 3.4 秒。改写问题 0.6 秒；检索 0.3 秒，里面是向量化 0.1 秒和向量库查询 0.2 秒；"
            "重排 0.4 秒；生成回答 2.1 秒。两次模型调用加起来占了 2.7 秒。")
    s.heading("一次 RAG 问答的 trace：时间花在哪一步", "一行是一个 span，缩进表示嵌套。横条的位置是它什么时候开始，长度是它用了多久")
    spans = [("trace：回答一个问题", 0, 0.0, 3.4, "root"), ("改写问题", 1, 0.0, 0.6, "llm"), ("检索", 1, 0.6, 0.9, "other"),
             ("向量化", 2, 0.6, 0.7, "other"), ("向量库查询", 2, 0.7, 0.9, "other"), ("重排", 1, 0.9, 1.3, "other"),
             ("生成回答", 1, 1.3, 3.4, "llm")]
    plot = Plot(s, 250, 92, 630, 300, 0, 3.4, 0, 1)
    for t in range(4):
        s.line(plot.x(t), plot.top, plot.x(t), plot.base, stroke=GRID)
        s.text(plot.x(t), plot.base + 18, f"{t} 秒", size=12, fill=INK2, anchor="middle")
    fills = {"root": SOFT, "llm": BLUE, "other": MUTED}
    for i, (name, level, start, end, kind) in enumerate(spans):
        y = 104 + i * 28
        s.text(24 + level * 18, y + 12, name, size=13, weight=600 if level == 0 else None)
        if kind == "root":
            s.rect(plot.x(start), y, plot.x(end) - plot.x(start), 16, SOFT, rx=4, stroke=AXIS)
        else:
            s.bar_right(plot.x(start), y, plot.x(end) - plot.x(start), 16, fills[kind])
        s.text(plot.x(end) + 8, y + 12, f"{end - start:.1f} 秒", size=12)
    s.legend(250, 336, [(BLUE, "box", "模型调用"), (MUTED, "box", "其他步骤")])
    return s


# ====================================================================== 5.3 成本
def agent_cost() -> Svg:
    s = Svg(720, 360, "Agent 每一轮都把前面的历史再发一遍",
            "堆叠柱状图，一共 15 轮。每一轮的输入分成两段：这一轮新增的内容，第一轮是 2000 个 token，之后每轮 1500；"
            "和前面各轮已经发过、这一轮又发了一遍的历史，从第 2 轮的 2000 涨到第 15 轮的 21500。"
            "15 轮一共发了 187500 个输入 token，其中 164500 个是重复发的。")
    s.heading("Agent 每一轮都把前面的历史再发一遍",
              "15 轮一共发了 187,500 个输入 token，其中 164,500 个是前面发过的，占 88%")
    plot = Plot(s, 76, 108, 680, 278, 0, 15, 0, 25_000)
    plot.grid_y([(v, "0" if v == 0 else f"{v // 1000}K") for v in range(0, 25_001, 5000)])
    total = repeated = 0
    for turn in range(1, 16):
        new = 2000 if turn == 1 else 1500
        history = 0 if turn == 1 else 2000 + 1500 * (turn - 2)
        total, repeated = total + new + history, repeated + history
        cx = plot.x(turn - 0.5)
        if history:
            s.rect(cx - 10, plot.y(history), 20, plot.base - plot.y(history), BLUE)
        gap = 2 if history else 0
        s.bar_up(cx - 10, plot.y(history) - gap, 20, plot.base - plot.y(new) - gap, ORANGE)
        s.text(cx, plot.base + 19, str(turn), size=12, fill=INK2, anchor="middle")
    assert (total, repeated) == (187_500, 164_500)
    s.text((plot.left + plot.right) / 2, plot.base + 40, "第几轮", size=12, fill=INK2, anchor="middle")
    s.legend(76, 88, [(BLUE, "box", "前面各轮发过的历史，这一轮又发了一遍"), (ORANGE, "box", "这一轮新增的")])
    s.text(plot.x(14.5) - 16, plot.y(23_000) - 8, "第 15 轮：23,000", size=12, anchor="end")
    return s


FIGURES = {
    "temperature": temperature,
    "attention": attention,
    "causal-mask": causal_mask,
    "prefix-cache": prefix_cache,
    "lora": lora,
    "vector-space": vector_space,
    "context-window": context_window,
    "lost-in-the-middle": lost_in_middle,
    "chunk-overlap": chunk_overlap,
    "ivf": ivf,
    "hnsw": hnsw,
    "compaction": compaction,
    "error-accumulation": error_accumulation,
    "rule-of-two": rule_of_two,
    "pass-k": pass_k,
    "confidence-interval": confidence_interval,
    "trace-waterfall": trace_waterfall,
    "agent-cost": agent_cost,
}


def main() -> int:
    notes.utf8_stdout()
    check = "--check" in sys.argv[1:]
    wanted = {f"{name}.svg": fn().render() for name, fn in FIGURES.items()}
    existing = {p.name: p for p in ASSETS.glob("*.svg")} if ASSETS.exists() else {}
    stale = [n for n, text in wanted.items() if n not in existing or notes.read(existing[n]) != text]
    extra = [n for n in existing if n not in wanted]
    if check:
        for n in stale:
            print(f"assets/{n} 不是最新的，重新运行 tools/figures.py")
        for n in extra:
            print(f"assets/{n} 不是 tools/figures.py 生成的")
        print(f"assets/：{len(wanted)} 张图，{'都是最新的' if not stale and not extra else f'{len(stale) + len(extra)} 个问题'}")
        return 1 if stale or extra else 0
    ASSETS.mkdir(exist_ok=True)
    for n in stale:
        notes.write(ASSETS / n, wanted[n])
    for n in extra:
        existing[n].unlink()
    print(f"assets/：{len(wanted)} 张图，更新了 {len(stale)} 张，删掉了 {len(extra)} 张多余的")
    return 0


if __name__ == "__main__":
    sys.exit(main())
