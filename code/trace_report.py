# 来自《5.2 可观测性与调试》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""读 traces.jsonl：汇总延迟、token 和成本，并把最慢的一次请求按树形打印出来。"""
import json
import statistics
from collections import defaultdict
from pathlib import Path

PRICE_IN, PRICE_OUT = 0.8, 2.7        # 元 / 百万 token，qwen3.8-flash 截至 2026-12 的价格。换成你所用模型的


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def show(spans: list[dict], trace_id: str) -> None:
    """把一个 trace 打印成树。"""
    children: dict[str, list[dict]] = defaultdict(list)
    for s in sorted((s for s in spans if s["trace_id"] == trace_id), key=lambda s: s["start"]):
        children[s["parent_id"]].append(s)

    def walk(parent: str, depth: int) -> None:
        for s in children[parent]:
            failed = f"  出错：{s['error']}" if "error" in s else ""
            tokens = f"  {s['input_tokens']}+{s['output_tokens']} token" if "input_tokens" in s else ""
            print(f"{'    ' * depth}{s['name']} [{s['kind']}] {s['seconds']}s{tokens}{failed}")
            walk(s["span_id"], depth + 1)

    walk("", 0)


if __name__ == "__main__":
    lines = Path("traces.jsonl").read_text(encoding="utf-8").splitlines()
    spans = [json.loads(line) for line in lines if line.strip()]
    requests = [s for s in spans if not s["parent_id"]]
    if not requests:
        raise SystemExit("traces.jsonl 里没有记录")

    latencies = [s["seconds"] for s in requests]
    tokens_in = sum(s.get("input_tokens", 0) for s in spans)
    tokens_out = sum(s.get("output_tokens", 0) for s in spans)
    cost = (tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1_000_000

    print(f"请求数：{len(requests)}")
    print(f"延迟：P50 {percentile(latencies, 0.5):.2f}s，P95 {percentile(latencies, 0.95):.2f}s")
    print(f"token：输入 {tokens_in}，输出 {tokens_out}，约 {cost:.4f} 元")
    print(f"出错的步骤：{sum(1 for s in spans if 'error' in s)}")

    print("\n各步骤的耗时：")
    by_name: dict[str, list[float]] = defaultdict(list)
    for s in spans:
        by_name[s["name"]].append(s["seconds"])
    for name, seconds in sorted(by_name.items(), key=lambda item: -sum(item[1])):
        print(f"  {name}：{len(seconds)} 次，平均 {statistics.mean(seconds):.2f}s，合计 {sum(seconds):.2f}s")

    slowest = max(requests, key=lambda s: s["seconds"])
    print(f"\n最慢的一次请求（{slowest['trace_id'][:8]}）：")
    show(spans, slowest["trace_id"])
