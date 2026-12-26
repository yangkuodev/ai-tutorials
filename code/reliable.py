# 来自《4.6 Agent的可靠性与安全》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""可靠性的两个小工具：瞬时错误自动重试，写操作幂等。"""
import functools
import hashlib
import json
import random
import time
from typing import Any, Callable


class TransientError(Exception):
    """超时、限流、网络抖动这类“再试一次可能就好”的错误。"""


def with_retry(func: Callable[..., Any], attempts: int = 3, base_delay: float = 0.5) -> Callable[..., Any]:
    """只重试瞬时错误。其他错误原样抛出，由 Agent 转成文字交给模型。"""

    @functools.wraps(func)
    def wrapper(**kwargs: Any) -> Any:
        for attempt in range(1, attempts + 1):
            try:
                return func(**kwargs)
            except TransientError:
                if attempt == attempts:
                    raise
                # 指数退避：0.5 秒、1 秒、2 秒……再加一点随机抖动，避免大家同时重试
                time.sleep(base_delay * 2 ** (attempt - 1) + random.uniform(0, 0.1))

    return wrapper


def idempotent(func: Callable[..., Any]) -> Callable[..., Any]:
    """参数完全相同的写操作只真正执行一次，之后直接返回上一次的结果。"""
    done: dict[str, Any] = {}

    @functools.wraps(func)
    def wrapper(**kwargs: Any) -> Any:
        raw = json.dumps(kwargs, sort_keys=True, ensure_ascii=False)
        key = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if key not in done:
            done[key] = func(**kwargs)
        return done[key]

    return wrapper


if __name__ == "__main__":
    calls = {"count": 0}

    def flaky_refund(order_id: str, amount: float) -> dict:
        calls["count"] += 1
        if calls["count"] == 1:
            raise TransientError("支付网关超时")             # 第一次故意失败
        return {"order_id": order_id, "refunded": amount, "refund_id": f"R{calls['count']:04d}"}

    refund = idempotent(with_retry(flaky_refund))

    print(refund(order_id="202612250001", amount=99.0))      # 第一次失败，自动重试后成功
    print(refund(order_id="202612250001", amount=99.0))      # 参数相同：不再执行，返回同一个 refund_id
    print("真正调用了支付网关", calls["count"], "次")           # 预期是 2 次：一次失败，一次成功
