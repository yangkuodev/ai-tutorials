# 来自《4.2 上下文工程与记忆》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""对话历史的压缩：超过阈值时，把较早的消息总结成摘要，最近几轮保留原文。"""
from llm import MODEL, NO_THINK, client

KEEP_RECENT = 4        # 最近的 4 条消息原样保留
MAX_CHARS = 1500       # 历史超过这个长度就压缩。这里故意设得很小方便观察，实际要按 token 数算

SUMMARY_PROMPT = """下面是一段对话里较早的部分。把它压缩成一份摘要，供之后继续这段对话时参考。
必须保留：用户的目标和明确提出的要求；已经确定的结论和决定；还没解决的问题；重要的事实和数字。
可以丢弃：寒暄；重复的内容；已经被推翻的说法；中间的试错过程。
用简洁的条目来写。"""


def compact(system: str, history: list[dict]) -> tuple[str, list[dict]]:
    """返回 (新的系统提示词, 新的历史)。不需要压缩时原样返回。"""
    if len(history) <= KEEP_RECENT or sum(len(m["content"]) for m in history) <= MAX_CHARS:
        return system, history

    cut = len(history) - KEEP_RECENT
    while cut > 0 and history[cut]["role"] != "user":    # 切分点落在 user 消息上，保证保留的部分以用户的话开头
        cut -= 1
    if cut == 0:
        return system, history
    old, recent = history[:cut], history[cut:]

    transcript = "\n".join(f"{m['role']}：{m['content']}" for m in old)
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": SUMMARY_PROMPT}, {"role": "user", "content": transcript}],
        extra_body=NO_THINK,
    )
    summary = resp.choices[0].message.content
    print(f"\n[压缩] {len(old)} 条旧消息 -> {len(summary)} 个字符的摘要\n{summary}\n")
    return f"{system}\n\n<之前对话的摘要>\n{summary}\n</之前对话的摘要>", recent


BASE_SYSTEM = "你是一个旅行规划助手，回答要简洁。"
system, history = BASE_SYSTEM, []

while True:
    user_input = input("你：").strip()
    if not user_input:
        break
    history.append({"role": "user", "content": user_input})
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": system}, *history],
        extra_body=NO_THINK,
    )
    reply = resp.choices[0].message.content
    history.append({"role": "assistant", "content": reply})
    print("助手：", reply)
    print(f"   （本次输入 {resp.usage.prompt_tokens} token）")
    system, history = compact(system, history)
