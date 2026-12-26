# 来自《3.6 RAG进阶形态》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""Agentic RAG：把检索做成工具，让模型自己决定查什么、查几次。"""
import json

from llm import MODEL, NO_THINK, client
from store import search

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_handbook",
            "description": (
                "在公司员工手册里检索。回答任何关于公司制度的问题之前，都要先调用它。"
                "一次只查一件事，问题涉及几件事就分几次调用。查不到时换一种说法再查一次。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索用的完整问题，例如“病假工资怎么算”"},
                },
                "required": ["query"],
            },
        },
    }
]

SYSTEM = """你是公司制度问答助手。
- 关于公司制度的问题，必须先用 search_handbook 检索，只根据检索到的内容回答。
- 每个结论后面用 [来源] 标出依据，来源用检索结果里的 path。
- 换着说法查了两次还找不到，就说“手册里没有提到”，不要自己补充。
- 问候和闲聊不需要检索。"""


def search_handbook(query: str) -> str:
    hits = search(query, top_k=3)
    return json.dumps([{"path": h["meta"]["path"], "text": h["text"]} for h in hits], ensure_ascii=False)


def run(question: str, max_turns: int = 6) -> str:
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    for _ in range(max_turns):
        resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS, extra_body=NO_THINK)
        message = resp.choices[0].message
        messages.append(message)
        if not message.tool_calls:
            return message.content or ""
        for call in message.tool_calls:
            try:
                result = search_handbook(**json.loads(call.function.arguments))
            except Exception as e:
                result = json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False)
            print(f"  [检索] {call.function.arguments}")
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return "抱歉，这个问题我没能查清楚。"


for question in (
    "你好",
    "年假没休完能留到明年吗？",
    "年假和病假分别有几天？能不能连着休？",
    "我在北京出差住了 3 晚，住宿最多能报多少？这笔钱要谁审批？",
    "公司有食堂吗？",
):
    print("问：", question)
    print("答：", run(question))
    print()
