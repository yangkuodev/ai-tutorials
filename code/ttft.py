# 来自《5.3 成本与延迟》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""测量首 token 时间、总耗时和生成速度。"""
import time

from llm import MODEL, NO_THINK, client


def measure(prompt: str) -> None:
    start = time.perf_counter()
    first = None
    tokens_out = 0
    stream = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        stream=True,
        stream_options={"include_usage": True},      # 让最后一块带上 token 用量
        extra_body=NO_THINK,
    )
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content and first is None:
            first = time.perf_counter() - start
        if chunk.usage:
            tokens_out = chunk.usage.completion_tokens
    total = time.perf_counter() - start
    if first is None:
        print(f"{prompt[:20]}……  没有收到内容")
        return
    speed = tokens_out / (total - first) if total > first else 0.0
    print(f"{prompt[:20]}……\n  首 token {first:.2f}s，总耗时 {total:.2f}s，输出 {tokens_out} token，约 {speed:.0f} token/s")


measure("用一句话解释什么是幂等。")
measure("用 500 字左右解释什么是幂等，并举三个例子。")
