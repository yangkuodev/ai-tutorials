# 来自《4.1 Agent循环与工具》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""用 agent.py 做一个能读写文件、会算数的数据助手。"""
import ast
import operator
from pathlib import Path

from agent import Agent, Tool, params

WORKSPACE = Path("workspace").resolve()
WORKSPACE.mkdir(exist_ok=True)
(WORKSPACE / "sales.csv").write_text(
    "region,month,amount\n华东,10,120\n华东,11,150\n华北,10,90\n华北,11,110\n华南,10,60\n华南,11,95\n",
    encoding="utf-8",
)


def safe_path(name: str) -> Path:
    path = (WORKSPACE / name).resolve()
    if not path.is_relative_to(WORKSPACE):       # 挡住 ../ 这类跳出工作目录的路径
        raise ValueError("只能访问 workspace 目录里的文件")
    return path


def list_files() -> list[str]:
    return sorted(p.name for p in WORKSPACE.iterdir())


def read_file(name: str) -> str:
    return safe_path(name).read_text(encoding="utf-8")


def write_file(name: str, content: str) -> str:
    safe_path(name).write_text(content, encoding="utf-8")
    return f"已写入 {name}，共 {len(content)} 个字符"


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def calculate(expression: str) -> float:
    """只支持四则运算。用语法树求值，不用 eval。"""

    def visit(node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            return OPS[type(node.op)](visit(node.left), visit(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -visit(node.operand)
        raise ValueError("只支持数字和 + - * / ( )")

    return visit(ast.parse(expression, mode="eval").body)


TEXT = {"type": "string"}
tools = [
    Tool("list_files", "列出工作目录里的所有文件名。", params(), list_files),
    Tool(
        "read_file",
        "读取工作目录里一个文本文件的全部内容。",
        params(name={**TEXT, "description": "文件名，例如 sales.csv"}),
        read_file,
    ),
    Tool(
        "write_file",
        "把内容写入工作目录里的文件。文件已存在会被覆盖。",
        params(name={**TEXT, "description": "文件名"}, content={**TEXT, "description": "要写入的完整内容"}),
        write_file,
        needs_confirm=True,
    ),
    Tool(
        "calculate",
        "计算一个四则运算表达式。凡是要算数都用它，不要心算。",
        params(expression={**TEXT, "description": "例如 (120 + 150) / 2"}),
        calculate,
    ),
]

agent = Agent(
    system=(
        "你是一个数据助手，在一个工作目录里干活。\n"
        "- 先看有哪些文件，再读需要的文件。\n"
        "- 所有计算都用 calculate 工具，不要心算。\n"
        "- 任务完成后，用一两句话说明做了什么、结论是什么。"
    ),
    tools=tools,
)

task = "统计 sales.csv 里每个区域的销售额合计和全部区域的总计，写成 Markdown 表格存到 report.md，然后告诉我哪个区域最高。"
print(agent.run(task))

print("\n--- 运行记录 ---")
for step in agent.steps:
    print(f"第 {step.turn} 轮  {step.tool}({step.arguments[:50]})  {step.seconds:.2f}s  -> {step.result[:50]!r}")
print(f"共 {len(agent.steps)} 次工具调用，{agent.tokens_used} 个 token")
