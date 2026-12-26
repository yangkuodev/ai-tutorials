# 来自《6.4 扩展机制》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""把暂存区的差异交给 claude -p 审查，返回结构化的结果。只用标准库。"""
import json
import shutil
import subprocess
import sys

SCHEMA = {
    "type": "object",
    "properties": {
        "risk": {"type": "string", "enum": ["low", "medium", "high"]},
        "issues": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["risk", "issues"],
}
PROMPT = "审查标准输入里的这份 diff。只报告影响正确性和安全的问题，不用管风格。risk 填整体的风险等级。"

claude = shutil.which("claude")              # 找到 claude 命令的完整路径
if claude is None:
    sys.exit("找不到 claude 命令")

diff = subprocess.run(
    ["git", "diff", "--staged"], capture_output=True, encoding="utf-8", errors="replace", check=True
).stdout
if not diff.strip():
    sys.exit("暂存区是空的，先执行 git add")

done = subprocess.run(
    [claude, "-p", PROMPT, "--output-format", "json", "--json-schema", json.dumps(SCHEMA), "--max-turns", "5"],
    input=diff, capture_output=True, encoding="utf-8", errors="replace",
)
if done.returncode != 0:
    sys.exit(f"claude 运行失败：{done.stderr[:500]}")

reply = json.loads(done.stdout)
if reply.get("is_error"):                    # 先确认不是出错，再用结果
    sys.exit(f"运行出错：{reply.get('result')}")
review = reply.get("structured_output")
if review is None:
    sys.exit("没有拿到结构化的结果")

print(f"风险：{review['risk']}，花费约 {reply.get('total_cost_usd', 0):.4f} 美元")
for issue in review["issues"]:
    print(" -", issue)
sys.exit(1 if review["risk"] == "high" else 0)
