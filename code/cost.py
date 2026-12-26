# 来自《5.3 成本与延迟》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""成本估算：单次请求、每月的总额、Agent 任务（有缓存和没缓存）。"""

# 百炼的价格，截至 2026-12，单位是元 / 百万 token：（输入，输出）。用之前去价格页核对
PRICES = {
    "qwen4-max": (10, 30),
    "qwen3.7-plus": (2, 8),
    "qwen3.8-flash": (0.8, 2.7),
    "qwen-flash": (0.15, 1.5),
}


def request_cost(model: str, tokens_in: int, tokens_out: int, cached: int = 0, cache_rate: float = 0.2) -> float:
    """一次请求的成本，单位是元。cached 是输入里命中缓存的 token 数，按输入价的 cache_rate 计费。"""
    price_in, price_out = PRICES[model]
    fresh = tokens_in - cached
    return (fresh * price_in + cached * price_in * cache_rate + tokens_out * price_out) / 1_000_000


def agent_cost(model: str, turns: int, base: int, growth: int, out_per_turn: int, cache: bool) -> tuple[int, float]:
    """一个 Agent 任务的总输入和成本。

    第一轮输入 base 个 token，之后每轮多 growth 个。
    cache=True 时，假设上一轮的输入在这一轮全部命中缓存（理想情况）。
    """
    total_in, cost = 0, 0.0
    for turn in range(turns):
        tokens_in = base + growth * turn
        cached = base + growth * (turn - 1) if cache and turn > 0 else 0
        total_in += tokens_in
        cost += request_cost(model, tokens_in, out_per_turn, cached)
    return total_in, cost


if __name__ == "__main__":
    print("RAG 问答：每次输入 3000、输出 400 token，每天 10 万次")
    for model in PRICES:
        once = request_cost(model, 3000, 400)
        print(f"  {model:<14} 每次 {once:.5f} 元  每天 {once * 100_000:>7.0f} 元  每月 {once * 100_000 * 30:>8.0f} 元")

    print("\nAgent 任务：15 轮，第一轮输入 2000，每轮增加 1500，每轮输出 200（qwen3.7-plus）")
    for cache in (False, True):
        total_in, cost = agent_cost("qwen3.7-plus", 15, 2000, 1500, 200, cache)
        print(f"  {'有缓存' if cache else '没缓存'}：总输入 {total_in} token，成本 {cost:.4f} 元")

    print("\n轮数对成本的影响（没缓存）")
    for turns in (5, 10, 20, 40):
        total_in, cost = agent_cost("qwen3.7-plus", turns, 2000, 1500, 200, False)
        print(f"  {turns:>2} 轮：总输入 {total_in:>9} token，成本 {cost:.3f} 元")
