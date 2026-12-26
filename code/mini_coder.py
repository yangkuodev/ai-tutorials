# 来自《6.1 AI编程工具的工作原理》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""一个迷你编码 Agent：按需搜索、精确替换式的编辑、要确认的命令执行。"""
import re
import subprocess
import sys
from pathlib import Path

from agent import Agent, Tool, params

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "demo_project").resolve()
SKIP = {".git", ".venv", "node_modules", "__pycache__"}
TEST_COMMAND = f'"{sys.executable}" -m unittest -q'

DEMO = {
    "cart.py": (
        "def total(items, discount=0.0):\n"
        "    # items: [(price, quantity)]; discount=0.1 means 10% off\n"
        "    amount = sum(price * quantity for price, quantity in items)\n"
        "    return round(amount * discount, 2)\n"
    ),
    "test_cart.py": (
        "import unittest\n"
        "\n"
        "from cart import total\n"
        "\n"
        "\n"
        "class TotalTest(unittest.TestCase):\n"
        "    def test_no_discount(self):\n"
        "        self.assertEqual(total([(10, 2), (5, 1)]), 25)\n"
        "\n"
        "    def test_discount(self):\n"
        "        self.assertEqual(total([(100, 1)], discount=0.1), 90)\n"
    ),
}

if not ROOT.exists():                       # 第一次运行：造一个带 bug 的小项目
    ROOT.mkdir(parents=True)
    for file_name, file_content in DEMO.items():
        (ROOT / file_name).write_text(file_content, encoding="utf-8")


def safe_path(name: str) -> Path:
    path = (ROOT / name).resolve()
    if not path.is_relative_to(ROOT):       # 挡住 ../ 这类跳出项目目录的路径
        raise ValueError("只能访问项目目录里的文件")
    return path


def visible(path: Path) -> bool:
    return path.is_file() and not SKIP.intersection(path.relative_to(ROOT).parts)


def list_files(pattern: str) -> list[str]:
    names = [p.relative_to(ROOT).as_posix() for p in sorted(ROOT.glob(pattern)) if visible(p)]
    return names[:200] or ["没有匹配的文件"]


def search(regex: str) -> list[str]:
    pattern = re.compile(regex)
    hits: list[str] = []
    for path in sorted(p for p in ROOT.rglob("*") if visible(p)):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue                        # 读不了的文件（比如二进制文件）跳过
        for number, line in enumerate(lines, 1):
            if pattern.search(line):
                hits.append(f"{path.relative_to(ROOT).as_posix()}:{number}: {line.strip()[:200]}")
                if len(hits) >= 50:
                    return hits + ["……结果超过 50 条，已截断。把正则写得更具体一些。"]
    return hits or ["没有匹配"]


def read_file(name: str, start: int, end: int) -> str:
    lines = safe_path(name).read_text(encoding="utf-8").splitlines()
    start = max(start, 1)
    body = "\n".join(f"{start + i:>5}  {line}" for i, line in enumerate(lines[start - 1:end]))
    return f"{name} 共 {len(lines)} 行。下面每行开头的数字是行号，不是文件内容：\n{body}"


def edit_file(name: str, old_text: str, new_text: str) -> str:
    path = safe_path(name)
    if not path.exists():
        if old_text:
            raise ValueError("文件不存在。要新建文件，把 old_text 留空。")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new_text, encoding="utf-8")
        return f"已新建 {name}"
    if not old_text:
        raise ValueError("文件已经存在，old_text 不能为空。")
    content = path.read_text(encoding="utf-8")
    count = content.count(old_text)
    if count == 0:
        raise ValueError("old_text 在文件里找不到。用 read_file 重新读一遍，原样复制要替换的内容，不要带行号。")
    if count > 1:
        raise ValueError(f"old_text 在文件里出现了 {count} 次。多带几行上下文，让它只匹配一处。")
    path.write_text(content.replace(old_text, new_text), encoding="utf-8")
    return f"已修改 {name}"


def run_command(command: str) -> str:
    done = subprocess.run(
        command, shell=True, cwd=ROOT, capture_output=True, timeout=120,
        encoding="utf-8", errors="replace",          # 解码不了的字符用占位符代替
    )
    output = (done.stdout + done.stderr).strip()
    return f"退出码 {done.returncode}\n{output[-3000:]}"


SYSTEM = f"""你是一个编码 Agent，在一个项目目录里干活。
工作方式：
1. 先了解情况：用 list_files 和 search 找到相关的文件，再用 read_file 读需要的部分。不要猜文件的内容。
2. 再动手：用 edit_file 修改。old_text 从 read_file 的结果里原样复制，不带行号，并且只匹配一处。
3. 最后验证：改完必须运行测试。测试命令：{TEST_COMMAND}
4. 测试没通过，就读输出、找原因、继续改，直到通过。
5. 结束时说明：改了哪个文件的哪一处，为什么这么改，测试的结果是什么。
不要通过修改测试文件来让测试通过。"""

TEXT = {"type": "string"}
INT = {"type": "integer"}
tools = [
    Tool("list_files", "按通配符列出项目里的文件。", params(pattern={**TEXT, "description": "例如 **/*.py"}), list_files),
    Tool(
        "search",
        "在项目的所有文本文件里按正则表达式搜索，返回“文件:行号: 内容”。",
        params(regex={**TEXT, "description": "Python 正则，例如 def total"}),
        search,
    ),
    Tool(
        "read_file",
        "读取文件的一段，每行开头带行号。",
        params(
            name={**TEXT, "description": "相对于项目根目录的路径"},
            start={**INT, "description": "起始行，从 1 开始"},
            end={**INT, "description": "结束行（包含）"},
        ),
        read_file,
    ),
    Tool(
        "edit_file",
        "把文件里的 old_text 精确替换成 new_text。old_text 必须在文件里恰好出现一次。要新建文件，把 old_text 留空。",
        params(
            name={**TEXT, "description": "相对于项目根目录的路径"},
            old_text={**TEXT, "description": "要被替换的原文，和文件内容一字不差"},
            new_text={**TEXT, "description": "替换成的新内容"},
        ),
        edit_file,
    ),
    Tool(
        "run_command",
        "在项目目录里执行一条命令行命令，返回退出码和输出的最后一部分。用来跑测试。",
        params(command={**TEXT, "description": "完整的命令"}),
        run_command,
        needs_confirm=True,
    ),
]

agent = Agent(system=SYSTEM, tools=tools, max_turns=20, max_repeats=10)
task = sys.argv[2] if len(sys.argv) > 2 else "测试没通过。找到原因并修好，让全部测试通过。"
print(agent.run(task))

print("\n--- 运行记录 ---")
for step in agent.steps:
    print(f"第 {step.turn} 轮  {step.tool}({step.arguments[:60]})  -> {step.result[:60]!r}")
print(f"共 {len(agent.steps)} 次工具调用，{agent.tokens_used} 个 token")
