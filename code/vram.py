# 来自《5.5 部署与本地模型》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""显存的粗略估算：权重加 KV 缓存。只用来建立数量级的概念，实际以压测为准。"""


def weights_gb(params_billion: float, bits: int) -> float:
    """十亿个参数 × 每个参数的字节数，约等于 GB。"""
    return params_billion * bits / 8


def kv_cache_gb(layers: int, kv_dim: int, context: int, concurrency: int, bits: int = 16) -> float:
    """每个请求、每一层、每个 token，要存一份 K 和一份 V，各 kv_dim 个数。"""
    return 2 * layers * kv_dim * context * concurrency * (bits / 8) / 1e9


if __name__ == "__main__":
    print("权重（GB）")
    print("  参数量    16 位     8 位     4 位")
    for size in (1.5, 8, 14, 32, 72):
        row = "".join(f"{weights_gb(size, bits):>9.1f}" for bits in (16, 8, 4))
        print(f"  {size:>5}B{row}")

    print("\nKV 缓存（GB）：32 层，每层 K、V 各 1024 维，16 位，上下文用满")
    for context, concurrency in ((4096, 1), (8192, 1), (8192, 10), (32768, 10)):
        size = kv_cache_gb(32, 1024, context, concurrency)
        print(f"  上下文 {context:>6}，并发 {concurrency:>2}：{size:>6.1f}")
