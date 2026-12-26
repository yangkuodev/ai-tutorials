# 来自《3.4 混合检索重排与查询改写》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""混合检索：BM25 和向量检索各取一批，用 RRF 融合，再用重排模型精排。"""
import math
import re
from collections import Counter

import httpx
import jieba
import numpy as np

from llm import API_KEY, BASE_URL, EMBED_MODEL, client

docs = [
    "错误码 E1042：支付网关超时。请检查网络后重试，仍然失败请联系支付组。",
    "错误码 E1043：账户余额不足。请提示用户充值后重试。",
    "错误码 E2001：登录凭证已过期。请重新登录。",
    "支付失败的常见原因包括网络超时、余额不足和银行卡限额。",
    "用户反馈付款页面一直转圈，通常是支付网关响应慢导致的。",
    "退款会在 3 到 5 个工作日内原路退回。",
]

# ---------- 1. 关键词检索：BM25 ----------


# 停用词：到处都出现、对区分文档没有帮助的词。这里只列了几个，正式的项目用现成的停用词表
STOPWORDS = {"的", "了", "是", "吗", "呢", "啊", "请", "和", "在", "会", "能", "什么", "怎么", "时候"}


def tokenize(text: str) -> list[str]:
    """分词，去掉标点和停用词。"""
    return [w for w in jieba.lcut(text.lower()) if re.search(r"\w", w) and w not in STOPWORDS]


class BM25:
    def __init__(self, corpus: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        tokens = [tokenize(d) for d in corpus]
        self.lengths = [len(t) for t in tokens]
        self.avgdl = sum(self.lengths) / len(corpus)
        self.freqs = [Counter(t) for t in tokens]                 # 每篇文档里每个词出现几次
        n = len(corpus)
        df = Counter(term for t in tokens for term in set(t))     # 每个词出现在几篇文档里
        self.idf = {term: math.log((n - count + 0.5) / (count + 0.5) + 1) for term, count in df.items()}

    def score(self, query_terms: list[str], index: int) -> float:
        freq, length = self.freqs[index], self.lengths[index]
        total = 0.0
        for term in query_terms:
            f = freq.get(term, 0)
            if f == 0:
                continue
            norm = f + self.k1 * (1 - self.b + self.b * length / self.avgdl)
            total += self.idf[term] * f * (self.k1 + 1) / norm
        return total

    def search(self, query: str, top_k: int = 20) -> list[int]:
        terms = tokenize(query)
        scores = [self.score(terms, i) for i in range(len(self.freqs))]
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        return [i for i in ranked[:top_k] if scores[i] > 0]      # 一个词都没匹配上的不要


# ---------- 2. 向量检索 ----------


def embed(texts: list[str]) -> np.ndarray:
    resp = client.embeddings.create(model=EMBED_MODEL, input=texts)   # 这里不超过 10 条，不用分批
    arr = np.array([item.embedding for item in resp.data])
    return arr / np.linalg.norm(arr, axis=1, keepdims=True)


doc_vectors = embed(docs)


def vector_search(query: str, top_k: int = 20) -> list[int]:
    scores = doc_vectors @ embed([query])[0]
    return [int(i) for i in np.argsort(scores)[::-1][:top_k]]


# ---------- 3. 融合：RRF ----------


def rrf(rankings: list[list[int]], k: int = 60) -> list[int]:
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1 / (k + rank)
    return sorted(scores, key=lambda doc_id: scores[doc_id], reverse=True)


# ---------- 4. 重排 ----------

# 百炼的重排接口和对话接口不在同一个路径下。换平台时这里要改成对应平台的地址和模型名
RERANK_URL = BASE_URL.replace("/compatible-mode/v1", "/compatible-api/v1/reranks")
RERANK_MODEL = "qwen3-rerank"


def rerank(query: str, candidates: list[str], top_n: int = 3) -> list[tuple[int, float]]:
    """返回 (候选列表里的下标, 相关度分数)，按分数从高到低。"""
    resp = httpx.post(
        RERANK_URL,
        headers={"Authorization": f"Bearer {API_KEY}"},
        json={"model": RERANK_MODEL, "query": query, "documents": candidates, "top_n": top_n},
        timeout=30,
    )
    resp.raise_for_status()
    return [(item["index"], item["relevance_score"]) for item in resp.json()["results"]]


# ---------- 5. 串起来 ----------

bm25 = BM25(docs)


def show(title: str, ids: list[int]) -> None:
    print(f"  {title}：", [docs[i][:10] for i in ids[:3]])


def hybrid_search(query: str, top_n: int = 3) -> list[tuple[int, float]]:
    keyword_ids = bm25.search(query)
    vector_ids = vector_search(query)
    fused = rrf([keyword_ids, vector_ids])
    show("关键词", keyword_ids)
    show("向量  ", vector_ids)
    show("融合  ", fused)
    reranked = rerank(query, [docs[i] for i in fused], top_n=top_n)
    return [(fused[index], score) for index, score in reranked]


for query in ("E1042 是什么问题", "买单的时候卡住不动了", "钱什么时候能退回来"):
    print(query)
    for doc_id, score in hybrid_search(query):
        print(f"  重排 {score:.2f}  {docs[doc_id]}")
    print()
