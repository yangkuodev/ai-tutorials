# 来自《5.2 可观测性与调试》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""一个最小的追踪模块：记录每一步的输入、输出、耗时和 token，写进 traces.jsonl。"""
import contextvars
import json
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from llm import MODEL, NO_THINK, client

TRACE_FILE = Path("traces.jsonl")
_trace_id: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="")
_parent_id: contextvars.ContextVar[str] = contextvars.ContextVar("parent_id", default="")


@contextmanager
def span(name: str, kind: str = "step", **attributes: Any) -> Iterator[dict]:
    """记录一步。用法：with span("检索", kind="retrieval", query=q) as s: ...  s["output"] = ..."""
    trace_token = None
    if not _trace_id.get():                         # 最外层的 span：开一个新的 trace
        trace_token = _trace_id.set(uuid.uuid4().hex)
    record: dict[str, Any] = {
        "trace_id": _trace_id.get(),
        "span_id": uuid.uuid4().hex[:16],
        "parent_id": _parent_id.get(),              # 空字符串表示这是最外层
        "name": name,
        "kind": kind,
        "start": time.time(),
        **attributes,
    }
    parent_token = _parent_id.set(record["span_id"])
    started = time.perf_counter()
    try:
        yield record
    except Exception as e:
        record["error"] = f"{type(e).__name__}: {e}"
        raise
    finally:
        record["seconds"] = round(time.perf_counter() - started, 3)
        _parent_id.reset(parent_token)
        if trace_token is not None:
            _trace_id.reset(trace_token)
        with TRACE_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def traced_chat(messages: list, name: str = "chat", **kwargs: Any):
    """包一层模型调用：记录完整的输入、输出和 token。"""
    with span(name, kind="llm", model=MODEL, input=messages) as s:
        resp = client.chat.completions.create(model=MODEL, messages=messages, extra_body=NO_THINK, **kwargs)
        message = resp.choices[0].message
        s["output"] = message.content
        s["tool_calls"] = [call.function.name for call in message.tool_calls or []]
        s["finish_reason"] = resp.choices[0].finish_reason
        s["input_tokens"] = resp.usage.prompt_tokens
        s["output_tokens"] = resp.usage.completion_tokens
        return resp


def fake_search(query: str) -> list[dict]:
    """假的检索，只为了让例子能独立运行。换成 3.3 的 search 就是真的。"""
    return [
        {"id": "policy-1", "text": "签收 7 天内可以无理由退货，运费由买家承担。"},
        {"id": "policy-2", "text": "质量问题可以在签收 15 天内换货，运费由商城承担。"},
    ]


def answer(question: str, user_id: str) -> str:
    with span("answer", kind="request", user_id=user_id, prompt_version="v1", input=question) as root:
        rewrite = traced_chat(
            [{"role": "user", "content": f"把下面的问题改写成适合检索的一句话，只输出改写的结果：\n{question}"}],
            name="rewrite",
        )
        query = rewrite.choices[0].message.content or question

        with span("retrieve", kind="retrieval", query=query) as s:
            docs = fake_search(query)
            s["output"] = [doc["id"] for doc in docs]

        context = "\n".join(doc["text"] for doc in docs)
        final = traced_chat(
            [
                {"role": "system", "content": "只根据资料回答。资料里没有的，就说不知道。"},
                {"role": "user", "content": f"资料：\n{context}\n\n问题：{question}"},
            ],
            name="generate",
        )
        root["output"] = final.choices[0].message.content or ""
        return root["output"]


if __name__ == "__main__":
    for q in ["东西买了 5 天能退吗？", "换货运费谁出？", "你们几点下班？"]:
        print(q, "->", answer(q, user_id="u_001"))
