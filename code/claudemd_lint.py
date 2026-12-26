# 来自《6.2 上下文管理》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""检查 CLAUDE.md、AGENTS.md 这类说明文件里常见的问题。只用标准库。"""
import re
import sys
from pathlib import Path

MAX_LINES = 200
FENCE = "`" * 3
VAGUE = ["保持代码整洁", "遵循最佳实践", "注意代码质量", "写高质量的代码", "best practices", "clean code"]
SHOUT = re.compile(r"\b(IMPORTANT|MUST|NEVER|ALWAYS|CRITICAL)\b|务必|千万|！！")
INLINE_CODE = re.compile(r"`[^`]*`")
IMPORT = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_~.][A-Za-z0-9_./~-]*)")
PATH = re.compile(r"`([A-Za-z0-9_.~][A-Za-z0-9_.~-]*/[A-Za-z0-9_./-]*)`")


def resolve(base: Path, target: str) -> Path:
    file = Path(target).expanduser()
    return file if file.is_absolute() else base / file


def prose_lines(text: str) -> list[tuple[int, str]]:
    """去掉围栏代码块，返回（行号，内容）。"""
    result, in_code = [], False
    for number, line in enumerate(text.splitlines(), 1):
        if line.strip().startswith(FENCE):
            in_code = not in_code
        elif not in_code:
            result.append((number, line))
    return result


def check(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    base = path.resolve().parent
    problems: list[str] = []
    total = len(text.splitlines())
    if total > MAX_LINES:
        problems.append(f"共 {total} 行，超过 {MAX_LINES} 行。只和一部分代码有关的内容，挪到带 paths 的规则文件或者技能里。")
    first_seen: dict[str, int] = {}
    for number, line in prose_lines(text):
        stripped = line.strip()
        for phrase in VAGUE:
            if phrase in stripped.lower():
                problems.append(f"第 {number} 行：“{phrase}”太空泛，没法照着做。换成能检查的具体做法，或者删掉。")
        if SHOUT.search(stripped):
            problems.append(f"第 {number} 行：用了强调词。不能有例外的规则写成钩子或者 deny 规则，其余的用平常的语气写。")
        for target in IMPORT.findall(INLINE_CODE.sub("", stripped)):     # 反引号里的 @ 不算导入
            target = target.rstrip(".")
            if not resolve(base, target).exists():
                problems.append(f"第 {number} 行：导入的 @{target} 不存在。")
        for target in PATH.findall(stripped):
            if not resolve(base, target).exists():
                problems.append(f"第 {number} 行：提到的 {target} 不存在，这一条可能已经过期。")
        if len(stripped) > 10:
            if stripped in first_seen:
                problems.append(f"第 {number} 行：和第 {first_seen[stripped]} 行重复。")
            first_seen.setdefault(stripped, number)
    return problems


def main() -> None:
    paths = [Path(arg) for arg in sys.argv[1:]] or [Path("CLAUDE.md")]
    failed = False
    for path in paths:
        if not path.exists():
            print(f"{path}：文件不存在")
            failed = True
            continue
        problems = check(path)
        print(f"{path}：{len(problems)} 个问题")
        for problem in problems:
            print("  -", problem)
        failed = failed or bool(problems)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
