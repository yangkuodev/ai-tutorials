"""重新生成 8.2 第五节“全部题目的索引”。题目来自第 0 到第 6 阶段各篇的“面试会怎么问”。

用法：py -X utf8 tools/build_index.py          重新生成
     py -X utf8 tools/build_index.py --check  只核对，不改文件

重新生成时保留已经打过的勾：同一道题原来是 [x]，生成之后还是 [x]。
改了任何一篇的“面试会怎么问”之后运行一次。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import notes

TARGET = notes.ROOT / "8-求职" / "8.2-面试题库.md"
STAGES = {
    "0-导读": "0 导读",
    "1-理论基础": "1 理论基础",
    "2-应用开发基础": "2 应用开发基础",
    "3-RAG": "3 RAG",
    "4-Agent": "4 Agent",
    "5-工程化": "5 工程化",
    "6-AI编程": "6 AI 编程",
}
ITEM = re.compile(r"^- \[([ xX])\] (.*)$")


def questions_of(path: Path) -> list[str]:
    lines = notes.read(path).split("\n")
    start = next((i for i, line in enumerate(lines) if line.strip() == "## 面试会怎么问"), None)
    if start is None:
        return []
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return [
        line.strip()[2:-2]
        for line in lines[start + 1:end]
        if line.strip().startswith("**") and line.strip().endswith("**") and line.count("**") == 2
    ]


def section_bounds(lines: list[str]) -> tuple[int, int, int]:
    """返回（第五节标题的行号，第一个三级标题的行号，下一个二级标题的行号）。"""
    start = next(i for i, line in enumerate(lines) if line.startswith("## 五、"))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    first = next((i for i in range(start + 1, end) if lines[i].startswith("### ")), end)
    return start, first, end


def build(checked: set[str]) -> tuple[list[str], int, int]:
    out: list[str] = []
    total = files = 0
    for folder, heading in STAGES.items():
        out += [f"### {heading}", ""]
        for path in sorted((notes.ROOT / folder).glob("*.md")):
            qs = questions_of(path)
            if not qs:
                continue
            files += 1
            total += len(qs)
            title = notes.read(path).split("\n", 1)[0].removeprefix("# ").strip()
            out += [f"**[{title}](../{folder}/{path.name})**", ""]
            out += [f"- [{'x' if q in checked else ' '}] {q}" for q in qs]
            out.append("")
    return out, files, total


def main() -> int:
    notes.utf8_stdout()
    check_only = "--check" in sys.argv
    lines = notes.read(TARGET).split("\n")
    start, first, end = section_bounds(lines)
    old = lines[first:end]
    checked = {m.group(2) for line in old if (m := ITEM.match(line)) and m.group(1) != " "}
    new, files, total = build(checked)
    same = [l for l in old if l.strip()] == [l for l in new if l.strip()]
    if check_only:
        print(f"面试题索引：{files} 篇，{total} 题，{'和各篇一致' if same else '和各篇对不上，需要重新生成'}")
        return 0 if same else 1
    if not same:
        notes.write(TARGET, "\n".join(lines[:first] + new + lines[end:]))
    print(f"面试题索引：{files} 篇，{total} 题，{'没有变化' if same else '已更新'}；保留了 {len(checked)} 个已打的勾")
    return 0


if __name__ == "__main__":
    sys.exit(main())
