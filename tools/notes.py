"""各个工具脚本共用的函数：找到笔记文件、按 README 的顺序排列、解析围栏代码块。

只用标准库。所有脚本都从笔记的根目录运行，比如：py -X utf8 tools/check.py
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
STAGE_DIR = re.compile(r"^(\d)-")          # 0-导读、1-理论基础……
ARTICLE_ID = re.compile(r"^(\d\.\d)-")     # 文件名开头的篇号
FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")
LINK = re.compile(r"(?<!\!)\[([^\]\n]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
IMAGE = re.compile(r"!\[([^\]\n]*)\]\(([^)\s]+)\)")
INLINE_CODE = re.compile(r"`[^`\n]*`")
# 代码块前面那一行里的“存成 `x.py`”
SAVE_AS = re.compile(r"(?:存成|新建|保存为|保存成|写进|放在)\s*`([^`]*?([A-Za-z_][A-Za-z0-9_]*)\.py)`")

NAV_BEGIN = "<!-- nav:begin -->"
NAV_END = "<!-- nav:end -->"


def utf8_stdout() -> None:
    """Windows 的控制台默认不是 UTF-8，输出中文之前先调一次。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def note_files() -> list[Path]:
    """全部笔记文件：README、各阶段目录、附录。不含 tools/、code/、assets/。"""
    files = [README]
    for folder in sorted(ROOT.iterdir()):
        if folder.is_dir() and (STAGE_DIR.match(folder.name) or folder.name == "附录"):
            files.extend(sorted(folder.glob("*.md")))
    return files


def article_id(path: Path) -> str:
    """篇号，比如 3.4。README 和术语表没有篇号，返回文件名。"""
    m = ARTICLE_ID.match(path.name)
    return m.group(1) if m else path.stem


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write(path: Path, text: str) -> None:
    """统一用 LF 换行、UTF-8 无 BOM 写回去。"""
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)


@dataclass
class Block:
    lang: str        # 围栏后面写的语言，没写就是空字符串
    start: int       # 开头围栏所在的行号，从 1 开始
    prev: str        # 围栏前面最近的一行非空文字
    body: str        # 去掉缩进之后的内容


def blocks(text: str) -> tuple[list[Block], int | None]:
    """返回全部围栏代码块，以及没有闭合的围栏的行号（都闭合了就是 None）。"""
    lines = text.split("\n")
    res: list[Block] = []
    cur = None
    for i, line in enumerate(lines):
        m = FENCE.match(line)
        if cur is None:
            if m:
                info = m.group(3).strip()
                j = i - 1
                while j >= 0 and not lines[j].strip():
                    j -= 1
                cur = [info.split()[0] if info else "", i + 1, len(m.group(1)), m.group(2)[0], len(m.group(2)),
                       lines[j].strip() if j >= 0 else "", []]
            continue
        if m and m.group(2)[0] == cur[3] and len(m.group(2)) >= cur[4] and not m.group(3).strip():
            n = cur[2]
            body = "\n".join(l[n:] if l[:n].strip() == "" else l.lstrip() for l in cur[6])
            res.append(Block(cur[0], cur[1], cur[5], body))
            cur = None
            continue
        cur[6].append(line)
    return res, (cur[1] if cur else None)


def prose(text: str) -> list[tuple[int, str]]:
    """去掉围栏代码块之后的正文，返回（行号，内容）。"""
    out, cur = [], None
    for no, line in enumerate(text.split("\n"), 1):
        m = FENCE.match(line)
        if cur is None:
            if m:
                cur = (m.group(2)[0], len(m.group(2)))
                continue
            out.append((no, line))
        elif m and m.group(2)[0] == cur[0] and len(m.group(2)) >= cur[1] and not m.group(3).strip():
            cur = None
    return out


def sections(text: str) -> dict[str, str]:
    """按二级标题切开正文（代码块里的 # 不算）。键是标题文字，开头到第一个二级标题之前的部分用 _head。"""
    res: dict[str, list[str]] = {"_head": []}
    cur = "_head"
    fence = None
    for line in text.split("\n"):
        m = FENCE.match(line)
        if fence is None and m:
            fence = (m.group(2)[0], len(m.group(2)))
        elif fence and m and m.group(2)[0] == fence[0] and len(m.group(2)) >= fence[1] and not m.group(3).strip():
            fence = None
        elif fence is None and line.startswith("## "):
            cur = line[3:].strip()
            res[cur] = []
            continue
        res[cur].append(line)
    return {k: "\n".join(v) for k, v in res.items()}


def readme_order() -> list[Path]:
    """README 目录里各篇出现的顺序，也就是学习的顺序。"""
    order: list[Path] = []
    seen = set()
    text = sections(read(README)).get("目录", "")
    for m in LINK.finditer(text):
        target = unquote(m.group(2).partition("#")[0])
        if not target.endswith(".md"):
            continue
        path = (ROOT / target).resolve()
        if path.exists() and path not in seen:
            seen.add(path)
            order.append(path)
    return order


def starred() -> set[str]:
    """README 目录里带 ★ 的篇号。"""
    text = sections(read(README)).get("目录", "")
    res = set()
    for line in text.split("\n"):
        m = re.match(r"- \[.\] ★ \[(\d\.\d) ", line)
        if m:
            res.add(m.group(1))
    return res


def hours_in_readme() -> dict[str, float]:
    """README 目录里每一篇写的用时（小时）。"""
    text = sections(read(README)).get("目录", "")
    res = {}
    for line in text.split("\n"):
        m = re.match(r"- \[.\] (?:★ )?\[(\d\.\d) [^\]]*\]\([^)]*\) — (?:约 )?([\d.]+) 小时", line)
        if m:
            res[m.group(1)] = float(m.group(2))
    return res


def prerequisites(text: str) -> tuple[str, list[str]]:
    """开头“前置知识”那一行（去掉括号里的补充说明），以及里面链接到的篇号。

    全角括号里的内容是补充说明，比如“（3.6 可以做完项目再读）”，里面的链接不算硬性的前置。
    """
    m = re.search(r"\*\*前置知识\*\*：(.*)", text)
    if not m:
        return "", []
    line = re.sub(r"（[^（）]*）", "", m.group(1))
    ids = []
    for lm in LINK.finditer(line):
        name = Path(unquote(lm.group(2).partition("#")[0])).name
        am = ARTICLE_ID.match(name)
        if am:
            ids.append(am.group(1))
    return line, ids


CN_NUM = {"一": "7.1", "二": "7.2", "三": "7.3"}


def expand_ids(first: str, last: str) -> list[str]:
    """3.1–3.5 这样的范围，展开成同一阶段里实际存在的篇号。"""
    ids = {article_id(p) for p in note_files()}
    stage, a, b = first[0], int(first[2]), int(last[2])
    return [f"{stage}.{n}" for n in range(a, b + 1) if f"{stage}.{n}" in ids]


def week_plan() -> tuple[dict[str, int], dict[str, tuple[int, int]], list[str]]:
    """读 README 的周计划表。

    返回三样东西：每一篇排在第几周；每个项目从第几周做到第几周；按学习顺序排好的篇号。
    表里“回看 ……”的内容不算。同一周里，先是“学什么”一栏，再是“做什么”一栏。
    """
    weeks: dict[str, int] = {}
    projects: dict[str, list[int]] = {}
    order: list[str] = []
    for line in sections(read(README)).get("时间安排", "").split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not cells[0].isdigit():
            continue
        week = int(cells[0])
        for cell in cells[1:]:
            for part in re.split(r"[，；。]", cell):
                if part.strip().startswith("回看"):
                    continue
                found = []
                for m in re.finditer(r"(\d\.\d)(?:–(\d\.\d))?|项目([一二三])", part):
                    if m.group(3):
                        projects.setdefault(CN_NUM[m.group(3)], []).append(week)
                        found.append(CN_NUM[m.group(3)])
                    else:
                        found += expand_ids(m.group(1), m.group(2) or m.group(1))
                for aid in found:
                    if aid not in CN_NUM.values():
                        weeks.setdefault(aid, week)
                    if aid not in order:
                        order.append(aid)
    return weeks, {k: (min(v), max(v)) for k, v in projects.items()}, order


def study_order() -> list[Path]:
    """按学习顺序排好的各篇：先是周计划里排了的，没排进周计划的按目录顺序接在后面。"""
    by_id = {article_id(p): p for p in readme_order() if ARTICLE_ID.match(p.name)}
    _, _, order = week_plan()
    res = [by_id[i] for i in order if i in by_id]
    res += [p for p in by_id.values() if p not in res]
    return res
