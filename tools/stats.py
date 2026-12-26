"""统计每一篇的体量，按同一个公式估算学习用时，和开头写的用时对比。

用法：py -X utf8 tools/stats.py

估算公式（只用于第 0 到第 6 阶段的知识笔记）：
    用时 = 0.4 小时（自测题和开口答面试题）
         + 正文汉字数 / 7000（读懂正文）
         + 代码行数 / 150（读、敲、跑代码）
    结果四舍五入到半小时。
公式只是为了让各篇的用时口径一致，不是测出来的。动手的内容不是代码的几篇
（0.1 收集招聘要求、6.3 的五个练习、6.6 的演练），公式会低估，这几篇另外加了时间。
"""
from __future__ import annotations

import re

import notes

CJK = re.compile(r"[\u4e00-\u9fff]")


def measure(text: str) -> dict[str, int]:
    blks, _ = notes.blocks(text)
    body = "\n".join(line for _, line in notes.prose(text))
    return {
        "汉字": len(CJK.findall(body)),
        "代码行": sum(len(b.body.split("\n")) for b in blks if b.lang not in ("mermaid", "text", "")),
        "流程图": sum(1 for b in blks if b.lang == "mermaid"),
        "插图": len(notes.IMAGE.findall(body)),
        "公式": sum(1 for line in body.split("\n") if line.strip() == "$$") // 2,
        "表格": len(re.findall(r"^\|[-: |]+\|\s*$", body, flags=re.M)),
    }


def estimate(m: dict[str, int]) -> float:
    return round((0.4 + m["汉字"] / 7000 + m["代码行"] / 150) * 2) / 2


def main() -> None:
    notes.utf8_stdout()
    hours = notes.hours_in_readme()
    stars = notes.starred()
    print(f"{'篇':<6}{'★':<3}{'写的':>5}{'公式':>6}{'汉字':>7}{'代码行':>6}{'流程图':>5}{'插图':>5}{'公式数':>5}{'表格':>5}")
    total = {"汉字": 0, "代码行": 0, "流程图": 0, "插图": 0, "公式": 0, "表格": 0}
    for path in notes.note_files():
        aid = notes.article_id(path)
        m = measure(notes.read(path))
        for k in total:
            total[k] += m[k]
        said = hours.get(aid)
        est = estimate(m) if aid[0] in "0123456" and said is not None else None
        flag = "  <- 写的比公式少" if est is not None and said < est else ""
        print(f"{aid:<6}{'★' if aid in stars else '':<3}{said if said is not None else '':>5}"
              f"{est if est is not None else '':>6}{m['汉字']:>7}{m['代码行']:>6}{m['流程图']:>5}{m['插图']:>5}{m['公式']:>5}{m['表格']:>5}{flag}")
    print("合计：" + "，".join(f"{k} {v}" for k, v in total.items()))


if __name__ == "__main__":
    main()
