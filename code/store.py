# 来自《3.3 向量检索与向量数据库》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""用 Chroma 做向量库：入库一次，之后直接查。"""
from pathlib import Path

import chromadb

from chunking import split_markdown
from llm import EMBED_MODEL, client

BATCH = 10

db = chromadb.PersistentClient(path="./chroma_db")       # 数据存在这个目录里，重启不丢
collection = db.get_or_create_collection(
    name="handbook",
    configuration={"hnsw": {"space": "cosine"}},         # 默认是 l2，这里改成余弦
)


def embed(texts: list[str]) -> list[list[float]]:
    vectors = []
    for i in range(0, len(texts), BATCH):
        resp = client.embeddings.create(model=EMBED_MODEL, input=texts[i:i + BATCH])
        vectors.extend(item.embedding for item in resp.data)
    return vectors


def ingest(path: str) -> None:
    chunks = split_markdown(Path(path).read_text(encoding="utf-8"), source=path)
    collection.upsert(                                   # 同一个 id 再写一次是更新，不会重复
        ids=[f"{path}#{c.index}" for c in chunks],
        embeddings=embed([c.embedding_text() for c in chunks]),     # 向量自己算好传进去
        documents=[c.text for c in chunks],
        metadatas=[
            {
                "source": c.source,
                "path": " > ".join(c.path),
                "chapter": c.path[1] if len(c.path) > 1 else "",
            }
            for c in chunks
        ],
    )


def search(question: str, top_k: int = 3, where: dict | None = None) -> list[dict]:
    res = collection.query(
        query_embeddings=embed([question]),
        n_results=top_k,
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    # 返回值是“列表的列表”，外层对应每个查询，这里只有一个查询，所以取 [0]
    rows = zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0])
    return [
        {"id": i, "text": doc, "meta": meta, "score": 1 - dist}     # 余弦距离 = 1 - 余弦相似度
        for i, doc, meta, dist in rows
    ]


if __name__ == "__main__":
    if collection.count() == 0:              # 只在第一次运行时入库
        ingest("handbook.md")
    print("库里有", collection.count(), "个片段")

    for hit in search("年假没休完能留到明年吗"):
        print(f"{hit['score']:.2f}", hit["meta"]["path"], "|", hit["text"][:30])

    print("--- 只在“3 报销”这一章里找 ---")
    for hit in search("超过多少钱需要审批", where={"chapter": "3 报销"}):
        print(f"{hit['score']:.2f}", hit["meta"]["path"], "|", hit["text"][:30])
