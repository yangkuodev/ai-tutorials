"""一条命令检查整套笔记。改完任何内容之后运行：py -X utf8 tools/check.py

检查的内容：
  1. 编码和换行：UTF-8 无 BOM，LF 换行，文件以换行结尾
  2. 链接和锚点：内部链接指向的文件、锚点、图片都存在；每一篇都能从 README 走到
  3. 固定结构：开头三行、各小节的顺序、“动手”开头的说明、自测题的折叠、资料来源的核实日期
  4. 表格的列数、公式的 $$ 成对
  5. 代码：python 块能通过语法检查；“存成 x.py”的模块不重名；跨篇的导入对得上；README 里写的“跑过多少段”和现在的段数一致
  6. 用时：每一篇开头写的用时和 README 一致；README 里的各项合计、★ 的篇数和小时数算得对
  7. 顺序：每一篇的前置知识，在周计划里都排在它前面；★ 的篇只依赖 ★ 的篇；项目的里程碑用时加得对
  8. 面试题索引（8.2 第五节）和各篇的题目一一对应
  9. 每一篇末尾的导航是最新的
 10. assets/ 里的图都被引用了，并且和 tools/figures.py 画出来的一样；code/ 和笔记里的代码一样
 11. 8.2 里写的几个数和实际的一致：40 道速答、带追问的题数、只出自不带 ★ 的篇的题、手写清单的段数

有问题时退出码是 1。“提示”不影响退出码。
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

import build_index
import nav
import notes

problems: list[str] = []
hints: list[str] = []
REQUIRED = ["## 为什么要学", "## 核心概念与原理", "## 动手", "## 常见的坑", "## 面试会怎么问", "## 自测题"]
STDLIB = set(sys.stdlib_module_names)


def slug(heading: str) -> str:
    """GitHub 风格的锚点：小写，去掉标点，空格变连字符。"""
    text = re.sub(r"`", "", heading.strip()).lower()
    kept = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch in "-_ " or cat[0] in "LN" or cat in ("Mn", "Mc"):
            kept.append(ch)
    return "".join(kept).replace(" ", "-")


files = notes.note_files()
texts = {p: p.read_bytes() for p in files}
decoded: dict[Path, str] = {}
anchors: dict[Path, set[str]] = {}


def check_encoding() -> None:
    for path, raw in texts.items():
        name = notes.rel(path)
        if raw.startswith(b"\xef\xbb\xbf"):
            problems.append(f"{name}：有 BOM")
        if b"\r" in raw:
            problems.append(f"{name}：有 CR 换行")
        if not raw.endswith(b"\n"):
            problems.append(f"{name}：结尾没有换行")
        text = raw.decode("utf-8")
        decoded[path] = text
        anchors[path] = {slug(line.lstrip("#")) for _, line in notes.prose(text) if re.match(r"^#{1,6} ", line)}


def check_links() -> tuple[int, int, int]:
    external = internal = images = 0
    from_readme: set[Path] = set()
    used_assets: set[Path] = set()
    for path in files:
        name = notes.rel(path)
        for no, line in notes.prose(decoded[path]):
            clean = notes.INLINE_CODE.sub("", line)
            for m in notes.IMAGE.finditer(clean):
                target = m.group(2)
                if re.match(r"^https?:", target):
                    continue
                images += 1
                dest = (path.parent / unquote(target)).resolve()
                if not dest.exists():
                    problems.append(f"{name}:{no}：图片不存在 {target}")
                else:
                    used_assets.add(dest)
                if not m.group(1).strip():
                    problems.append(f"{name}:{no}：图片没有写说明文字 {target}")
            for m in notes.LINK.finditer(clean):
                target = m.group(2)
                if re.match(r"^(https?:|mailto:)", target):
                    external += 1
                    continue
                internal += 1
                file_part, _, anchor = target.partition("#")
                dest = path if not file_part else (path.parent / unquote(file_part)).resolve()
                if not dest.exists():
                    problems.append(f"{name}:{no}：链接指向不存在的文件 {target}")
                    continue
                if path == notes.README:
                    from_readme.add(dest)
                if anchor and dest.suffix == ".md" and dest in anchors and unquote(anchor).lower() not in anchors[dest]:
                    problems.append(f"{name}:{no}：锚点不存在 {target}")
    for path in files:
        if path != notes.README and path.resolve() not in from_readme:
            problems.append(f"{notes.rel(path)}：README 里没有指向它的链接")
    assets = notes.ROOT / "assets"
    if assets.is_dir():
        for f in sorted(assets.iterdir()):
            if f.suffix.lower() in (".svg", ".png") and f.resolve() not in used_assets:
                problems.append(f"assets/{f.name}：没有任何一篇引用这张图")
    return external, internal, images


def check_structure() -> None:
    readme_hours = notes.hours_in_readme()
    entry = re.compile(r"\[([^\]]+)\]\(([^)]+\.md)\)")
    readme_titles = {}
    for m in entry.finditer(notes.sections(decoded[notes.README]).get("目录", "")):
        readme_titles.setdefault((notes.ROOT / unquote(m.group(2))).resolve(), m.group(1))
    norm = lambda s: re.sub(r"[\s：:，,、·]", "", s)  # noqa: E731
    for path in files:
        if path == notes.README:
            continue
        name = notes.rel(path)
        text = decoded[path]
        lines = text.split("\n")
        stage = name.split("/")[0]
        if not lines[0].startswith("# "):
            problems.append(f"{name}：第一行不是一级标题")
        title = lines[0][2:].strip()
        want = readme_titles.get(path.resolve())
        if want and stage != "附录" and norm(want) != norm(title):
            problems.append(f"{name}：标题“{title}”和 README 里的“{want}”不一样")
        body = [l for _, l in notes.prose(text)]
        if sum(1 for l in body if l.strip() == "$$") % 2:
            problems.append(f"{name}：$$ 不成对")
        if stage == "附录":
            continue
        head = "\n".join(lines[:8])
        first_key = "**做什么**" if stage.startswith("7") else "**这篇解决什么问题**"
        for key in (first_key, "**预计用时**", "**前置知识**"):
            if key not in head:
                problems.append(f"{name}：开头缺少 {key}")
        mt = re.search(r"\*\*预计用时\*\*：(?:约 )?([\d.]+)", head)
        aid = notes.article_id(path)
        if mt and aid in readme_hours and float(mt.group(1)) != readme_hours[aid]:
            problems.append(f"{name}：开头写的用时是 {mt.group(1)} 小时，README 里是 {readme_hours[aid]} 小时")
        if stage[0] in "0123456":
            pos = -1
            for sec in REQUIRED:
                if sec not in body:
                    problems.append(f"{name}：缺少小节 {sec}")
                    continue
                idx = body.index(sec)
                if idx < pos:
                    problems.append(f"{name}：小节 {sec} 的顺序不对")
                pos = idx
            if "## 资料来源" not in body:
                problems.append(f"{name}：没有“资料来源”小节")
            else:
                src = notes.sections(text).get("资料来源", "")
                if "](http" in src and not re.search(r"核实于 \d{4}-\d{2}-\d{2}", src):
                    problems.append(f"{name}：资料来源里有外部链接，但没有核实日期")
            idx = body.index("## 动手") if "## 动手" in body else -1
            if idx >= 0:
                nxt = next((l for l in body[idx + 1:] if l.strip()), "")
                if not nxt.startswith(">") and aid != "0.1":
                    problems.append(f"{name}：“动手”开头没有说明代码检查情况的那一行")
            if text.count("<details>") != text.count("</details>") or text.count("<details>") < 1:
                problems.append(f"{name}：自测题的 details 标签不成对或者没有")
            if text.count("<summary>") != text.count("</summary>"):
                problems.append(f"{name}：summary 标签不成对")


def check_tables() -> None:
    for path in files:
        name = notes.rel(path)
        rows = notes.prose(decoded[path])
        i = 0
        while i < len(rows):
            line = rows[i][1]
            if line.lstrip().startswith("|") and i + 1 < len(rows) and re.match(r"^\s*\|[\s:|-]+\|\s*$", rows[i + 1][1]):
                cols = len(re.findall(r"(?<!\\)\|", line))
                j = i
                while j < len(rows) and rows[j][1].lstrip().startswith("|"):
                    n = len(re.findall(r"(?<!\\)\|", rows[j][1]))
                    if n != cols:
                        problems.append(f"{name}:{rows[j][0]}：表格这一行有 {n - 1} 列，表头是 {cols - 1} 列")
                    j += 1
                i = j
            else:
                i += 1


def module_defs(tree: ast.Module) -> set[str]:
    """模块级定义的名字：赋值、导入、函数、类。只看最外层和 if / try 里面。"""
    names: set[str] = set()

    def targets(t: ast.AST) -> None:
        if isinstance(t, ast.Name):
            names.add(t.id)
        elif isinstance(t, (ast.Tuple, ast.List)):
            for e in t.elts:
                targets(e)

    def walk(body: list[ast.stmt]) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Import):
                names.update((a.asname or a.name).split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.update(a.asname or a.name for a in node.names)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    targets(t)
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                targets(node.target)
            elif isinstance(node, (ast.If, ast.While, ast.For, ast.With)):
                walk(node.body)
                walk(getattr(node, "orelse", []))
            elif isinstance(node, ast.Try):
                walk(node.body)
                for h in node.handlers:
                    walk(h.body)
                walk(node.orelse)
                walk(node.finalbody)

    walk(tree.body)
    return names


def check_code() -> tuple[int, int, set[str]]:
    total = 0
    modules: dict[str, list[tuple[str, int, set[str]]]] = {}
    parsed = []
    third_party: set[str] = set()
    for path in files:
        name = notes.rel(path)
        blks, unclosed = notes.blocks(decoded[path])
        if unclosed:
            problems.append(f"{name}:{unclosed}：代码围栏没有闭合")
        for b in blks:
            if b.lang != "python":
                continue
            total += 1
            try:
                tree = ast.parse(b.body)
            except SyntaxError as e:
                problems.append(f"{name}:{b.start + (e.lineno or 0)}：python 语法错误：{e.msg}")
                continue
            m = notes.SAVE_AS.search(b.prev)
            if m:
                modules.setdefault(m.group(2), []).append((name, b.start, module_defs(tree)))
            parsed.append((name, b.start, tree))
    for mod, places in modules.items():
        if len(places) > 1:
            where = "、".join(f"{n}:{s}" for n, s, _ in places)
            problems.append(f"{mod}.py 在多处被要求存成同名文件，后一个会覆盖前一个：{where}")
    for name, start, tree in parsed:
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                if top in modules:
                    for a in node.names:
                        if not any(a.name in d for _, _, d in modules[top]):
                            problems.append(f"{name}:{start}：from {node.module} import {a.name}，但 {top}.py 里没有这个名字")
                elif top not in STDLIB:
                    third_party.add(top)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in modules and top not in STDLIB:
                        third_party.add(top)
    return total, len(modules), third_party


def stage_prerequisites(line: str) -> list[str]:
    """前置知识里“第 3 阶段”“第 0 到第 6 阶段”“[3.1] 到 [3.5]”这类写法指的篇号。"""
    ids = {notes.article_id(p) for p in files}
    res: list[str] = []
    stages: set[str] = set()
    for m in re.finditer(r"第 (\d) 到第 (\d) 阶段", line):
        stages.update(str(n) for n in range(int(m.group(1)), int(m.group(2)) + 1))
    for m in re.finditer(r"第 ([\d、]+) 阶段", line):
        stages.update(m.group(1).split("、"))
    for s in stages:
        res += sorted(i for i in ids if i[0] == s and re.fullmatch(r"\d\.\d", i))
    for m in re.finditer(r"\[(\d\.\d)[^\]]*\]\([^)]*\) 到 \[(\d\.\d)[^\]]*\]\([^)]*\)", line):
        res += notes.expand_ids(m.group(1), m.group(2))
    return res


def check_order() -> None:
    weeks, projects, order = notes.week_plan()
    stars = notes.starred()
    for path in files:
        aid = notes.article_id(path)
        if not re.fullmatch(r"\d\.\d", aid):
            continue
        line, ids = notes.prerequisites(decoded[path])
        soft = "先跳过" in line          # 8.2：没学过的部分先跳过，不算硬性的前置
        pres = list(dict.fromkeys(ids + stage_prerequisites(line)))
        mine = projects[aid][0] if aid in projects else weeks.get(aid)
        if mine is None:
            problems.append(f"{notes.rel(path)}：周计划里没有排这一篇")
            continue
        for p in pres:
            theirs = projects[p][1] if p in projects else weeks.get(p)
            if theirs is None:
                continue
            late = theirs > mine or (theirs == mine and p in order and aid in order
                                     and order.index(p) > order.index(aid))
            if late and not soft:
                problems.append(f"{notes.rel(path)}：排在第 {mine} 周，但前置的 {p} 排在第 {theirs} 周")
            if aid in stars and p not in stars and not soft:
                problems.append(f"{notes.rel(path)}：带 ★，但前置的 {p} 不带 ★，最短路径走不通")


def check_hours() -> dict[str, float]:
    hours = notes.hours_in_readme()
    stars = notes.starred()
    readme = decoded[notes.README]
    know = sum(v for k, v in hours.items() if k[0] in "0123456")
    proj = sum(v for k, v in hours.items() if k[0] == "7")
    job = sum(v for k, v in hours.items() if k[0] == "8")
    m = re.search(r"知识笔记 ([\d.]+) 小时，三个项目 ([\d.]+) 小时，求职准备 ([\d.]+) 小时", readme)
    if not m:
        problems.append("README：没有找到“知识笔记 … 小时，三个项目 … 小时，求职准备 … 小时”这句话")
    else:
        for label, said, real in (("知识笔记", m.group(1), know), ("三个项目", m.group(2), proj), ("求职准备", m.group(3), job)):
            if abs(float(said) - real) > 0.01:
                problems.append(f"README：{label}写的是 {said} 小时，按目录加起来是 {real:g} 小时")
    m = re.search(r"带 ★ 的 (\d+) 篇，约 ([\d.]+) 小时", readme)
    star_hours = sum(hours.get(s, 0) for s in stars)
    if not m:
        problems.append("README：没有找到“带 ★ 的 … 篇，约 … 小时”这句话")
    else:
        if int(m.group(1)) != len(stars):
            problems.append(f"README：写的是 {m.group(1)} 篇带 ★，目录里实际有 {len(stars)} 篇")
        if abs(float(m.group(2)) - star_hours) > 2.5:
            problems.append(f"README：★ 路径写的是约 {m.group(2)} 小时，按目录加起来是 {star_hours:g} 小时")
    return {"知识笔记": know, "三个项目": proj, "求职准备": job, "★ 路径": star_hours}


def check_milestones() -> None:
    """项目任务书里各个里程碑的用时，加起来要等于开头写的用时。"""
    for path in files:
        if not notes.rel(path).startswith("7-"):
            continue
        text = decoded[path]
        total = sum(float(x) for x in re.findall(r"^\| M\d [^|]*\| ([\d.]+) 小时 \|", text, flags=re.M))
        head = re.search(r"\*\*预计用时\*\*：(?:约 )?([\d.]+)", text)
        if head and abs(total - float(head.group(1))) > 0.01:
            problems.append(f"{notes.rel(path)}：里程碑加起来是 {total:g} 小时，开头写的是 {head.group(1)} 小时")


def check_generated() -> None:
    lines = decoded[build_index.TARGET].split("\n")
    _, first, end = build_index.section_bounds(lines)
    checked = {m.group(2) for line in lines[first:end] if (m := build_index.ITEM.match(line)) and m.group(1) != " "}
    new, _, _ = build_index.build(checked)
    if [l for l in lines[first:end] if l.strip()] != [l for l in new if l.strip()]:
        problems.append("8.2 第五节的索引和各篇的题目对不上。运行 py -X utf8 tools/build_index.py")
    order = nav.articles()
    stale = [notes.rel(p) for p in order if decoded[p] != nav.with_nav(p, order)]
    if stale:
        problems.append(f"{len(stale)} 篇末尾的导航不是最新的（比如 {stale[0]}）。运行 py -X utf8 tools/nav.py")


def check_question_bank() -> None:
    """8.2 里写的几个数：40 道速答，几道带追问，几道只出自不带 ★ 的篇，手写清单有几段。"""
    path = next((p for p in files if notes.article_id(p) == "8.2"), None)
    if path is None:
        return
    name, text, stars = notes.rel(path), decoded[path], notes.starred()
    quick = next((v for k, v in notes.sections(text).items() if k.startswith("二、")), "")
    lines = quick.split("\n")
    heads = [(i, re.match(r"\*\*(\d+)\. ", l)) for i, l in enumerate(lines)]
    heads = [(i, int(m.group(1))) for i, m in heads if m]
    if [n for _, n in heads] != list(range(1, 41)):
        problems.append(f"{name}：第二节的速答不是从 1 到 40 连着编号的")
        return
    unstarred, chains = [], 0
    for (i, n), (j, _) in zip(heads, heads[1:] + [(len(lines), 0)]):
        ids = [m.group(1) for m in (notes.ARTICLE_ID.match(Path(unquote(l.group(2).partition("#")[0])).name)
                                    for l in notes.LINK.finditer(lines[i])) if m]
        if not ids:
            problems.append(f"{name}：第 {n} 题的题目后面没有出处的链接")
        elif not set(ids) & stars:
            unstarred.append(n)
        body = lines[i + 1:j]
        if "往下追问：" in body:
            chains += 1
            items = [l for l in body if re.match(r"\d+\. \*\*", l)]
            if len(items) != 3:
                problems.append(f"{name}：第 {n} 题的追问应该是 3 条，现在是 {len(items)} 条")
    listed = "、".join(str(n) for n in unstarred)
    said = f"有 {len(unstarred)} 道只出自不带 ★ 的篇"
    if f"{said}（第 {listed} 题）" not in text:
        problems.append(f"{name}：只出自不带 ★ 的篇的速答现在是 {len(unstarred)} 道（第 {listed} 题），和“怎么用”里写的不一致")
    if said not in decoded[notes.README]:
        problems.append(f"README：“最短求职路径”里要写“{said}”")
    for pattern in (r"其中 (\d+) 道带三层追问", r"第二节里有 (\d+) 道题带了追问"):
        m = re.search(pattern, text)
        if not m or int(m.group(1)) != chains:
            problems.append(f"{name}：带追问的题现在是 {chains} 道，和文字里写的不一致（{pattern}）")
    drills = [l for l in text.split("\n") if re.match(r"\| \d+ \| \[\d\.\d\]", l)]
    if len(drills) != 10 or "十段" not in text:
        problems.append(f"{name}：手写清单应该是十段，现在是 {len(drills)} 段")
    for row in drills:
        aid = re.match(r"\| \d+ \| \[(\d\.\d)\]", row).group(1)
        cell = row.split("|")[2]
        if ("★" in cell) != (aid in stars):
            problems.append(f"{name}：手写清单里 {aid} 的 ★ 和 README 的目录不一致")
        for code in re.findall(r"`code/([^`]+)`", row):
            if not (notes.ROOT / "code" / code).exists():
                problems.append(f"{name}：手写清单提到的 code/{code} 不存在")


def check_run_claim(py_blocks: int) -> None:
    """README 里写着哪一天把多少段代码实跑过。加了代码没有重跑，这个数就对不上。"""
    m = re.search(r"(\d{4}-\d{2}-\d{2}) 把笔记里的 (\d+) 段 Python 代码", decoded[notes.README])
    if not m:
        problems.append("README：“代码核实到什么程度”里要写明哪一天把多少段 Python 代码跑过")
    elif int(m.group(2)) != py_blocks:
        problems.append(f"README：写的是 {m.group(1)} 跑过 {m.group(2)} 段 Python 代码，现在有 {py_blocks} 段。"
                        "用 tools/run_code.py 重跑之后，把段数和日期改过来")


def check_generated_dirs() -> None:
    """code/ 是从笔记里抽出来的，assets/ 里的图是脚本画的。来源改了，要重新生成。"""
    for folder, script, what in (("code", "extract_code.py", "和笔记里的代码对不上"),
                                 ("assets", "figures.py", "里的图和 tools/figures.py 画出来的不一样")):
        path = notes.ROOT / "tools" / script
        if not path.exists() or not (notes.ROOT / folder).is_dir():
            continue
        done = subprocess.run([sys.executable, "-X", "utf8", str(path), "--check"], capture_output=True, cwd=notes.ROOT)
        if done.returncode:
            problems.append(f"{folder}/ {what}。运行 py -X utf8 tools/{script}")


def main() -> int:
    notes.utf8_stdout()
    check_encoding()
    external, internal, images = check_links()
    check_structure()
    check_tables()
    py_blocks, modules, third_party = check_code()
    check_run_claim(py_blocks)
    check_order()
    totals = check_hours()
    check_milestones()
    check_generated()
    check_question_bank()
    check_generated_dirs()

    print(f"笔记文件：{len(files)} 个")
    print(f"链接：内部 {internal} 个，外部 {external} 个；图片 {images} 张")
    print(f"代码：python 块 {py_blocks} 个，存成文件的模块 {modules} 个，用到的第三方包：{'、'.join(sorted(third_party))}")
    print("用时：" + "，".join(f"{k} {v:g} 小时" for k, v in totals.items()))
    print(f"\n问题：{len(problems)} 个")
    for p in problems:
        print("  -", p)
    if hints:
        print(f"\n提示：{len(hints)} 个")
        for h in hints:
            print("  -", h)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
