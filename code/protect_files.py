# 来自《6.4 扩展机制》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""PreToolUse 钩子：拦截对受保护文件的修改。只用标准库。"""
import json
import sys

PROTECTED = [".env", "migrations/", ".git/"]

sys.stderr.reconfigure(encoding="utf-8")
try:
    event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
except (json.JSONDecodeError, UnicodeDecodeError):
    print("已拦截：读不到钩子的输入", file=sys.stderr)
    sys.exit(2)

path = (event.get("tool_input") or {}).get("file_path", "").replace("\\", "/")
for pattern in PROTECTED:
    if pattern in path:
        print(f"已拦截：{path} 匹配受保护的模式 {pattern}。不要修改它。确实需要的话，停下来告诉用户。", file=sys.stderr)
        sys.exit(2)
sys.exit(0)
