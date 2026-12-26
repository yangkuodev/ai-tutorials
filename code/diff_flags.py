# 来自《6.5 质量与风险》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""扫描 git diff，标出审查时要重点看的地方。它只帮你分配注意力，不能代替审查。只用标准库。"""
import re
import subprocess
import sys

ADDED_RULES = [
    (re.compile(r"^\s*except(\s+(Exception|BaseException))?\s*:"), "捕获了所有异常，看里面是不是直接忽略了"),
    (re.compile(r"unittest\.skip|pytest\.mark\.(skip|xfail)|pytest\.skip\("), "跳过了测试"),
    (re.compile(r"#\s*type:\s*ignore|#\s*noqa|pragma:\s*no cover|@ts-ignore|eslint-disable"), "关掉了检查"),
    (re.compile(r"(?i)(api[_-]?key|secret|token|passw(or)?d)\w*\s*[:=]\s*[\"'][^\"']{8,}[\"']"), "像是写死的密钥"),
    (re.compile(r"verify\s*=\s*False|\beval\(|\bexec\(|shell\s*=\s*True"), "有安全风险的写法"),
    (re.compile(r"\b(TODO|FIXME|HACK)\b"), "留了待办"),
    (re.compile(r"\bbreakpoint\(\)|pdb\.set_trace\(\)"), "留了调试断点"),
]
REMOVED_RULES = [
    (re.compile(r"^\s*(assert\b|self\.assert\w+\()"), "删掉了一条断言"),
    (re.compile(r"^\s*def test_\w+"), "删掉了一个测试"),
]
FILE_RULES = [
    (
        re.compile(r"(^|/)(requirements[^/]*\.txt|pyproject\.toml|package\.json|go\.mod|Cargo\.toml|build\.gradle(\.kts)?)$"),
        "依赖有变化，核对新增的包",
    ),
    (
        re.compile(r"(^|/)(CLAUDE(\.local)?\.md|AGENTS\.md|\.mcp\.json)$|(^|/)\.claude/"),
        "给 AI 的指令或者权限配置有变化，像审代码一样审",
    ),
    (re.compile(r"(^|/)\.github/workflows/"), "CI 的配置有变化"),
]
HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def scan(diff: str) -> list[str]:
    findings: list[str] = []
    old_path = path = ""
    new_line = 0
    old_left = new_left = 0                 # 当前这一段修改里，旧文件和新文件各还剩多少行没读
    for line in diff.splitlines():
        if old_left <= 0 and new_left <= 0:            # 不在一段修改的内部：只可能是文件头或者段头
            if line.startswith("--- "):
                old_path = line[6:] if line.startswith("--- a/") else line[4:]
            elif line.startswith("+++ "):
                new_path = line[6:] if line.startswith("+++ b/") else line[4:]
                path = old_path if new_path == "/dev/null" else new_path
                findings += [f"{path}  [{message}]" for rule, message in FILE_RULES if rule.search(path)]
            elif match := HUNK.match(line):
                old_left = int(match.group(1) or 1)
                new_line = int(match.group(2))
                new_left = int(match.group(3) or 1)
            continue
        mark, text = line[:1], line[1:]
        if mark == "+":
            for rule, message in ADDED_RULES:
                if rule.search(text):
                    findings.append(f"{path}:{new_line}  [{message}]  {text.strip()[:80]}")
            new_line += 1
            new_left -= 1
        elif mark == "-":
            for rule, message in REMOVED_RULES:
                if rule.search(text):
                    findings.append(f"{path}  [{message}]  {text.strip()[:80]}")
            old_left -= 1
        elif mark != "\\":                  # 反斜杠开头的是“文件末尾没有换行”的提示，其余的是上下文行
            new_line += 1
            old_left -= 1
            new_left -= 1
    return findings


def main() -> None:
    if sys.argv[1:] == ["-"]:               # 从标准输入读 diff
        diff = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    else:
        done = subprocess.run(
            ["git", "diff", *(sys.argv[1:] or ["HEAD"])], capture_output=True, encoding="utf-8", errors="replace"
        )
        if done.returncode != 0:
            sys.exit(done.stderr.strip() or "git diff 失败")
        diff = done.stdout
    findings = scan(diff)
    for finding in findings:
        print(finding)
    print(f"共 {len(findings)} 处需要重点看。没有标出来的地方不代表没有问题。")


if __name__ == "__main__":
    main()
