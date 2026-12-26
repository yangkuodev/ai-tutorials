"""把各篇“动手”里要求存成文件的代码和数据，抽到 code/ 目录。

笔记是唯一的来源：要改代码就改笔记，再运行这个脚本重新生成 code/。

    py -X utf8 tools/extract_code.py           # 重新生成 code/
    py -X utf8 tools/extract_code.py --check   # 只检查 code/ 和笔记是不是一致

抽的范围：
- 前一行写着“存成 `x.py`”（或者“新建 `x.py`”）的 Python 代码块，存成 code/x.py。
- 下面 DATA 表里列出的数据文件，比如 handbook.md、eval_set.jsonl。
各篇里只用来演示一个知识点、没有要求存成文件的片段不抽。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import notes

CODE = notes.ROOT / "code"

# （篇号，笔记里写的文件名）-> code/ 里的相对路径。
# 规则：那一篇里第一个“前一行写着 存成（或者 新建、准备一个）`文件名`”的非 Python 代码块。
DATA = {
    ("0.3", ".env"): ".env.example",
    ("0.3", "requirements.txt"): "requirements.txt",
    ("3.1", "handbook.md"): "handbook.md",
    ("3.5", "eval_set.jsonl"): "eval_set.jsonl",
    ("5.1", "cases.jsonl"): "cases.jsonl",
    ("5.6", "dataset.jsonl"): "dataset.jsonl",
    ("6.2", "CLAUDE.md"): "claudemd_demo/CLAUDE.md",
    ("6.5", "sample.diff"): "sample.diff",
}
# 没有文档字符串的文件，在 code/README.md 里显示的说明。
DATA_NOTE = {
    ".env.example": "复制成 `.env`，填上自己的 key",
    "requirements.txt": "2026-12-26 实跑时各个包的版本。包升级之后跑不通时用它装回去",
    "hello.py": "第一次调用：回答、结束原因、token 用量",
    "stream.py": "流式输出",
    "server.py": "用 FastAPI 把模型的流式输出转成 SSE 接口",
    "vision.py": "把图片发给模型：本地图片转成 data URL",
    "handbook.md": "示例知识库：一份虚构的员工手册，第 3 阶段都用它",
    "eval_set.jsonl": "检索的评估集，给 `eval_retrieval.py` 用",
    "cases.jsonl": "评估用例，给 `evals.py` 用",
    "claudemd_demo/CLAUDE.md": "故意写坏的样例，给 `claudemd_lint.py` 试用",
    "dataset.jsonl": "故意放了几种有问题的数据，给 `check_dataset.py` 试用",
    "sample.diff": "一份差异的样例，给 `diff_flags.py` 试用",
}

HEADER = "# 来自《{title}》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。\n"

README_HEAD = """# 笔记里的代码

这个目录是脚本从各篇“动手”里抽出来的，一共 {n_py} 个 Python 文件、{n_data} 个数据文件。
不用手工从笔记里复制，把整个目录的内容复制到你的 `ai-lab` 里就能用（`ai-lab` 怎么建见 [0.3](../{env_note})）。

- **不要直接改这里的文件。** 笔记是唯一的来源，重新生成会覆盖这里的改动。练习时改的是你 `ai-lab` 里的那一份。
- 各篇里只用来演示一个知识点、没有要求存成文件的片段不在这里，照着笔记敲。
- 三个实战项目没有参考代码，那是要你自己写的。
- 重新生成：在笔记的根目录运行 `py -X utf8 tools/extract_code.py`。

## 文件和出处

| 文件 | 出自 | 说明 |
|---|---|---|
"""


def collect() -> tuple[dict[str, str], list[tuple[str, Path, str]], list[str]]:
    """返回：要生成的文件（相对路径 -> 内容）、出处（相对路径，笔记，说明）、发现的问题。"""
    files: dict[str, str] = {}
    origin: list[tuple[str, Path, str]] = []
    problems: list[str] = []
    wanted = dict(DATA)
    for path in notes.readme_order():
        aid = notes.article_id(path)
        title = path.stem.replace("-", " ", 1)
        found, _ = notes.blocks(notes.read(path))
        for b in found:
            if b.lang == "python":
                m = notes.SAVE_AS.search(b.prev)
                if not m:
                    continue
                name = f"{m.group(2)}.py"
                if name in files:
                    problems.append(f"{notes.rel(path)}:{b.start}: {name} 和前面的某一篇重名")
                    continue
                files[name] = HEADER.format(title=title) + b.body.rstrip("\n") + "\n"
                doc = b.body.lstrip().split("\n", 1)[0].strip()
                desc = doc.strip('"').strip() if doc.startswith('"""') else ""
                origin.append((name, path, desc.rstrip("。") or DATA_NOTE.get(name, "")))
                continue
            for (want_aid, shown), target in list(wanted.items()):
                if want_aid == aid and re.search(rf"(?:存成|新建|准备一个)\s*`{re.escape(shown)}`", b.prev):
                    files[target] = b.body.rstrip("\n") + "\n"
                    origin.append((target, path, DATA_NOTE.get(target, "")))
                    del wanted[(want_aid, shown)]
                    break
    for (aid, shown), target in wanted.items():
        problems.append(f"{aid} 里没找到要存成 `{shown}` 的代码块（应该生成 code/{target}）")
    return files, origin, problems


def readme(files: dict[str, str], origin: list[tuple[str, Path, str]]) -> str:
    env_note = next(notes.rel(p) for p in notes.readme_order() if notes.article_id(p) == "0.3")
    n_py = sum(1 for f in files if f.endswith(".py"))
    out = README_HEAD.format(n_py=n_py, n_data=len(files) - n_py, env_note=env_note)
    for name, path, desc in origin:
        out += f"| `{name}` | [{notes.article_id(path)}](../{notes.rel(path)}) | {desc} |\n"
    return out


def main() -> int:
    notes.utf8_stdout()
    check = "--check" in sys.argv[1:]
    files, origin, problems = collect()
    files["README.md"] = readme(files, origin)

    existing = {p.relative_to(CODE).as_posix(): p for p in CODE.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts} if CODE.exists() else {}
    stale = [n for n, text in files.items() if n not in existing or notes.read(existing[n]) != text]
    extra = [n for n in existing if n not in files]

    if check:
        problems += [f"code/{n} 和笔记不一致，重新运行 tools/extract_code.py" for n in stale]
        problems += [f"code/{n} 在笔记里找不到出处" for n in extra]
        for p in problems:
            print(p)
        print(f"code/：{len(files)} 个文件，{'和笔记一致' if not problems else f'{len(problems)} 个问题'}")
        return 1 if problems else 0

    for n in stale:
        target = CODE / n
        target.parent.mkdir(parents=True, exist_ok=True)
        notes.write(target, files[n])
    for n in extra:
        existing[n].unlink()
    for p in problems:
        print(p)
    print(f"code/：{len(files)} 个文件，更新了 {len(stale)} 个，删掉了 {len(extra)} 个多余的")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
