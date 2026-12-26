"""给每一篇的末尾加上“上一篇 / 下一篇 / 回到目录”。顺序取自 README 的周计划，也就是学习的顺序。

用法：py -X utf8 tools/nav.py          重新生成全部导航
     py -X utf8 tools/nav.py --check  只检查，不改文件

导航放在两个注释标记之间，重复运行不会叠加。调整了周计划、改了某一篇的标题之后重新运行一次。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import notes


def title_of(path: Path) -> str:
    return notes.read(path).split("\n", 1)[0].removeprefix("# ").strip()


def link(src: Path, dst: Path) -> str:
    target = Path(os.path.relpath(dst, src.parent)).as_posix()
    return f"[{title_of(dst)}]({target})"


def articles() -> list[Path]:
    """要加导航的篇：目录里有篇号的那些，按周计划的学习顺序。术语表是查阅用的，不加。"""
    return notes.study_order()


def nav_block(path: Path, order: list[Path]) -> str:
    i = order.index(path)
    parts = ["按学习顺序"]
    if i > 0:
        parts.append("上一篇：" + link(path, order[i - 1]))
    if i + 1 < len(order):
        parts.append("下一篇：" + link(path, order[i + 1]))
    parts.append(f"[回到目录]({Path(os.path.relpath(notes.README, path.parent)).as_posix()})")
    return f"{notes.NAV_BEGIN}\n\n---\n\n{' · '.join(parts)}\n\n{notes.NAV_END}\n"


def strip_nav(text: str) -> str:
    """去掉已有的导航，返回以单个换行结尾的正文。"""
    if notes.NAV_BEGIN in text:
        head, _, rest = text.partition(notes.NAV_BEGIN)
        _, _, tail = rest.partition(notes.NAV_END)
        text = head + tail
    return text.rstrip("\n") + "\n"


def with_nav(path: Path, order: list[Path]) -> str:
    return strip_nav(notes.read(path)) + "\n" + nav_block(path, order)


def main() -> int:
    notes.utf8_stdout()
    check_only = "--check" in sys.argv
    order = articles()
    stale = []
    for path in order:
        want = with_nav(path, order)
        if notes.read(path) != want:
            stale.append(notes.rel(path))
            if not check_only:
                notes.write(path, want)
    if check_only:
        print(f"导航：{len(order)} 篇，需要更新 {len(stale)} 篇")
        for name in stale:
            print("  -", name)
        return 1 if stale else 0
    print(f"导航：{len(order)} 篇，更新了 {len(stale)} 篇")
    return 0


if __name__ == "__main__":
    sys.exit(main())
