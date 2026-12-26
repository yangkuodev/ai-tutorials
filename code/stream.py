# 来自《0.3 环境准备与第一次调用》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
from llm import MODEL, NO_THINK, client

stream = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "写一首关于秋天的四行诗。"}],
    stream=True,
    stream_options={"include_usage": True},   # 让最后一块带上 token 用量
    extra_body=NO_THINK,
)

for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
    if chunk.usage:
        print("\n", chunk.usage)
