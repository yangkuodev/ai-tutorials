# 来自《3.2 文档解析与切分》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""两种切分：递归字符切分，按 Markdown 标题切分。"""
import re
from dataclasses import dataclass, field
from pathlib import Path

SEPARATORS = ["\n\n", "\n", "。", "；", "，", ""]   # 优先级从高到低，最后的空字符串表示硬切
FENCE = "`" * 3                                     # Markdown 代码块的围栏


def recursive_split(text: str, max_chars: int = 300, separators: list[str] | None = None) -> list[str]:
    """按分隔符的优先级递归切分，尽量在自然的边界断开。"""
    separators = SEPARATORS if separators is None else separators
    if len(text) <= max_chars:
        return [text] if text.strip() else []
    if not separators or separators[0] == "":
        return [text[i:i + max_chars] for i in range(0, len(text), max_chars)]

    sep, rest = separators[0], separators[1:]
    parts = text.split(sep)
    pieces = [p + sep for p in parts[:-1]] + [parts[-1]]    # 把分隔符留在每段末尾，不丢标点

    chunks, buffer = [], ""
    for piece in pieces:
        if len(buffer) + len(piece) <= max_chars:           # 还装得下，继续攒
            buffer += piece
            continue
        if buffer.strip():
            chunks.append(buffer)
        if len(piece) > max_chars:                          # 这一段本身就太长，用下一级分隔符再切
            chunks.extend(recursive_split(piece, max_chars, rest))
            buffer = ""
        else:
            buffer = piece
    if buffer.strip():
        chunks.append(buffer)
    return chunks


def add_overlap(chunks: list[str], overlap: int = 40) -> list[str]:
    """给每个片段的开头补上前一个片段的结尾。"""
    result = []
    for i, chunk in enumerate(chunks):
        prefix = chunks[i - 1][-overlap:] if i > 0 else ""
        result.append(prefix + chunk)
    return result


# ---------- 按 Markdown 标题切分，并记下标题路径 ----------

HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass
class Chunk:
    text: str
    path: list[str] = field(default_factory=list)   # 标题路径，例如 ["示例科技员工手册", "2 假期", "2.1 年假"]
    source: str = ""
    index: int = 0

    def embedding_text(self) -> str:
        """向量化用的文本：把标题路径拼在前面，让片段自带上下文。"""
        return " > ".join(self.path) + "\n" + self.text if self.path else self.text


def split_markdown(markdown: str, source: str = "", max_chars: int = 300) -> list[Chunk]:
    chunks: list[Chunk] = []
    path: list[str] = []      # 当前所在的标题路径
    lines: list[str] = []     # 当前小节的正文

    def flush() -> None:
        body = "\n".join(lines).strip()
        lines.clear()
        for piece in recursive_split(body, max_chars):
            chunks.append(Chunk(text=piece.strip(), path=list(path), source=source, index=len(chunks)))

    in_code = False
    for line in markdown.splitlines():
        if line.strip().startswith(FENCE):
            in_code = not in_code                 # 代码块里的 # 不是标题
        match = None if in_code else HEADING.match(line)
        if match is None:
            lines.append(line)
            continue
        flush()                                   # 遇到新标题，先把上一节的正文收掉
        level = len(match.group(1))
        del path[level - 1:]                      # 回到上一级
        path.append(match.group(2).strip())
    flush()
    return chunks


if __name__ == "__main__":
    text = Path("handbook.md").read_text(encoding="utf-8")

    print("=== 递归字符切分 ===")
    for chunk in recursive_split(text, max_chars=200):
        print(len(chunk), repr(chunk[:40]))

    print("\n=== 按标题切分 ===")
    for chunk in split_markdown(text, source="handbook.md"):
        print(chunk.index, " > ".join(chunk.path), "|", repr(chunk.text[:30]))

    print("\n=== 向量化时实际用的文本 ===")
    print(split_markdown(text, source="handbook.md")[3].embedding_text())
