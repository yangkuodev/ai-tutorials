# 来自《3.1 RAG全景与最小实现》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""最小的 RAG：读文本，切分，向量化，检索，生成。"""
from pathlib import Path

import numpy as np

from llm import EMBED_MODEL, MODEL, NO_THINK, client

BATCH = 10  # text-embedding-v4 每次请求最多 10 条

# ---------- 离线部分：建库 ----------


def split(text: str) -> list[str]:
    """最简单的切分：按空行分段，一段一个片段，丢掉只有一行标题的段。"""
    parts = [p.strip() for p in text.split("\n\n")]
    return [p for p in parts if p and not (p.startswith("#") and "\n" not in p)]


def embed(texts: list[str]) -> np.ndarray:
    vectors = []
    for i in range(0, len(texts), BATCH):
        resp = client.embeddings.create(model=EMBED_MODEL, input=texts[i:i + BATCH])
        vectors.extend(item.embedding for item in resp.data)
    arr = np.array(vectors)
    return arr / np.linalg.norm(arr, axis=1, keepdims=True)   # 归一化，之后点积就是余弦相似度


chunks = split(Path("handbook.md").read_text(encoding="utf-8"))
chunk_vectors = embed(chunks)          # 这里的“向量库”就是内存里的一个矩阵
print(f"共 {len(chunks)} 个片段")

# ---------- 在线部分：问答 ----------

SYSTEM = """你是公司制度问答助手，只根据<资料>里的内容回答问题。
规则：
1. 资料里没有答案时，直接说“资料里没有提到”，不要自己补充。
2. 每个结论后面用 [编号] 标出依据的是哪条资料。
3. 回答要简洁。"""


def retrieve(question: str, top_k: int = 3) -> list[tuple[int, float]]:
    """返回最相关的 top_k 个片段的下标和相似度。"""
    query_vector = embed([question])[0]
    scores = chunk_vectors @ query_vector
    best = np.argsort(scores)[::-1][:top_k]
    return [(int(i), float(scores[i])) for i in best]


def answer(question: str) -> str:
    hits = retrieve(question)
    for i, score in hits:                                  # 把检索结果打出来，排错全靠它
        print(f"   {score:.2f}  {chunks[i][:30]!r}")
    context = "\n\n".join(f"[{n}] {chunks[i]}" for n, (i, _) in enumerate(hits, start=1))
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"<资料>\n{context}\n</资料>\n\n问题：{question}"},
        ],
        temperature=0,
        extra_body=NO_THINK,
    )
    return resp.choices[0].message.content


for question in (
    "年假没休完能留到明年吗？",
    "我工作 12 年了，一年有几天年假？",
    "去上海出差，酒店一晚最多能报多少？",
    "电脑坏了找谁？",
    "公司有食堂吗？",
):
    print("问：", question)
    print("答：", answer(question))
    print()
