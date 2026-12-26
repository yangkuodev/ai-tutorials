# 来自《6.3 从需求到验证的工作流》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""生成 6.3 的练习项目：一个有两个 bug 的小工具库，带两个能通过的测试。只用标准库。"""
from pathlib import Path

FILES = {
    "textkit.py": '''import re


def slugify(title: str) -> str:
    """Turn a title into a URL slug: lowercase words joined by hyphens."""
    text = title.strip().lower()
    return re.sub("[^a-z0-9]+", "-", text)


def truncate(text: str, limit: int) -> str:
    """Cut text to at most `limit` characters, ending with an ellipsis if cut."""
    if len(text) <= limit:
        return text
    return text[:limit] + "..."
''',
    "test_textkit.py": '''import unittest

from textkit import slugify, truncate


class TextkitTest(unittest.TestCase):
    def test_slugify_basic(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_truncate_short(self):
        self.assertEqual(truncate("abc", 5), "abc")
''',
    "CLAUDE.md": """# 命令
- 跑全部测试：python -m unittest -q
- 只跑一个测试：python -m unittest -q test_textkit.TextkitTest.test_slugify_basic
""",
}

root = Path("practice")
root.mkdir(exist_ok=True)
for name, content in FILES.items():
    (root / name).write_text(content, encoding="utf-8")
print(f"已生成 {root.resolve()}")
