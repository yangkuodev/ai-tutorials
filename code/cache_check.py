# 来自《5.3 成本与延迟》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""验证提示词缓存：同一段长前缀连发两次，第二次应该命中；前缀改一个地方，就不命中了。"""
import time

from llm import MODEL, NO_THINK, client

# 一段超过 1024 token 的固定内容，模拟很长的系统提示词
LONG_PROMPT = "你是仓储助手，根据下面的规则回答。\n" + "\n".join(
    f"第 {i} 条：订单号以 {i:04d} 结尾的包裹，由 {i % 7 + 1} 号仓发出。" for i in range(1, 301)
)


def ask(system: str, question: str) -> None:
    start = time.perf_counter()
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            },
            {"role": "user", "content": question},
        ],
        extra_body=NO_THINK,
    )
    details = resp.usage.prompt_tokens_details
    created = getattr(details, "cache_creation_input_tokens", None)
    cached = getattr(details, "cached_tokens", None)
    seconds = time.perf_counter() - start
    print(f"{question}\n  输入 {resp.usage.prompt_tokens} token，创建缓存 {created}，命中缓存 {cached}，耗时 {seconds:.2f}s")


ask(LONG_PROMPT, "订单号以 0042 结尾的包裹由几号仓发出？")                         # 第一次：创建缓存
ask(LONG_PROMPT, "订单号以 0100 结尾的包裹由几号仓发出？")                         # 第二次：前缀相同，应该命中
ask(f"现在是 {time.strftime('%H:%M:%S')}。" + LONG_PROMPT, "订单号以 0007 结尾的呢？")    # 开头加了时间：不命中
