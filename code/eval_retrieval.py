# 来自《3.5 RAG评估与排错》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""检索评估：命中率、召回率、MRR，并按问题类型分组。"""
import json
from collections import defaultdict
from pathlib import Path

from store import search


def load_eval_set(path: str = "eval_set.jsonl") -> list[dict]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def matched_section(hit: dict, relevant: list[str]) -> str | None:
    """这个片段属于哪个标注的小节。都不属于就返回 None。"""
    return next((section for section in relevant if section in hit["meta"]["path"]), None)


def evaluate_retrieval(cases: list[dict], k: int = 3) -> None:
    by_type: dict[str, list[dict]] = defaultdict(list)
    for case in cases:
        if not case["relevant"]:
            continue                                   # 没有答案的问题不参与检索评估
        hits = search(case["question"], top_k=k)
        found = [matched_section(hit, case["relevant"]) for hit in hits]
        first = next((rank for rank, section in enumerate(found, start=1) if section), None)
        covered = {section for section in found if section}
        row = {
            "hit": first is not None,
            "recall": len(covered) / len(case["relevant"]),
            "rr": 1 / first if first else 0.0,
        }
        by_type[case["type"]].append(row)
        by_type["全部"].append(row)
        if not row["hit"]:                             # 没命中的打出来，这是最有价值的输出
            print("未命中：", case["question"], "->", [hit["meta"]["path"] for hit in hits])

    print(f"\n{'类型':<8}{'数量':>4}{'Hit@' + str(k):>8}{'Recall':>8}{'MRR':>8}")
    for name, rows in by_type.items():
        n = len(rows)
        hit = sum(r["hit"] for r in rows) / n
        recall = sum(r["recall"] for r in rows) / n
        mrr = sum(r["rr"] for r in rows) / n
        print(f"{name:<8}{n:>4}{hit:>8.2f}{recall:>8.2f}{mrr:>8.2f}")


if __name__ == "__main__":
    cases = load_eval_set()
    for k in (1, 3, 5):
        evaluate_retrieval(cases, k=k)
