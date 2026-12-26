# 来自《0.3 环境准备与第一次调用》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
from llm import MODEL, NO_THINK, client

resp = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": "你是一个说话简洁的助手。"},
        {"role": "user", "content": "用一句话解释什么是大语言模型。"},
    ],
    extra_body=NO_THINK,
)

print(resp.choices[0].message.content)   # 模型的回答
print(resp.choices[0].finish_reason)     # 为什么停下：stop 表示正常结束
print(resp.usage)                        # 这次调用用了多少 token
