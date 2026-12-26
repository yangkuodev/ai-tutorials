"""一个假的、兼容 OpenAI 接口的本地服务，用来在没有 API key 的情况下实跑笔记里的代码。

    py -X utf8 tools/fake_llm.py --port 18765

它能验证的：代码用真实的 SDK 发出请求、解析响应、走完流式、工具调用、结构化输出这些分支，不报错。
它不能验证的：真实平台的模型名、接口地址、计费字段对不对，以及真模型会怎么回答。

接口：
- POST /v1/chat/completions   对话。支持流式、工具调用、response_format。
- POST /v1/embeddings         向量。按字和相邻两个字的哈希生成，字面重合多的文本，向量也接近。
- POST 路径里带 rerank 的地址    重排。按字面重合打分，返回百炼文档里的那种结构。
- POST /__script              设定接下来每一次对话调用要返回什么（测控制流用），见 set_script。
- GET  /__calls               取出到目前为止收到的对话请求。

没有设定脚本时，回答按下面的规则生成：
1. 请求里带了工具，而且最后一条消息不是工具结果：挑一个和用户的话字面最接近的工具来调用。
2. 最后一条是工具结果：给出一句最终的回答。
3. response_format 是 json_schema：按 Schema 生成一个最小的合法对象。
4. response_format 是 json_object：从提示词里找一个能解析的 JSON 样例原样返回，找不到就返回 {}。
5. 其余：返回一句带着用户原话开头的文字。
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
CALLS: list[dict] = []           # 收到的对话请求
SCRIPT: list | None = None       # None 表示没有设定脚本，按规则回答。每一项是字典，或者一个接收请求体、返回字典的函数
PROMPTS: list[str] = []          # 见过的提示词，用来模拟提示词缓存
COUNTER = 0
EMBED_BATCH_LIMIT = 10           # 百炼 text-embedding-v4 一次最多 10 条


def text_of(message: dict) -> str:
    """消息的文字内容。content 可能是字符串，也可能是分段的列表（多模态）。"""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return ""


def grams(text: str) -> set[str]:
    text = re.sub(r"\s+", "", text.lower())
    return set(text) | {text[i:i + 2] for i in range(len(text) - 1)}


def overlap(a: str, b: str) -> float:
    ga, gb = grams(a), grams(b)
    return len(ga & gb) / (len(ga) ** 0.5 * len(gb) ** 0.5) if ga and gb else 0.0


def from_schema(schema: dict, root: dict, hint: str = "") -> object:
    """按 JSON Schema 生成一个最小的合法值。"""
    if "$ref" in schema:
        node = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node[part]
        return from_schema(node, root, hint)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [s for s in schema[key] if s.get("type") != "null"] or schema[key]
            return from_schema(options[0], root, hint)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), kind[0])
    if kind == "object" or "properties" in schema:
        return {k: from_schema(v, root, hint) for k, v in schema.get("properties", {}).items()}
    if kind == "array":
        return [from_schema(schema.get("items", {"type": "string"}), root, hint)]
    if kind == "integer":
        return int(max(schema.get("minimum", 1), 1))
    if kind == "number":
        return float(max(schema.get("minimum", 1), 1))
    if kind == "boolean":
        return True
    if kind == "null":
        return None
    if schema.get("format") == "date":
        return "2026-01-01"
    return hint[:40] or "示例"


def example_json(messages: list[dict]) -> str:
    """从提示词里找第一个能解析成对象的 JSON 样例。"""
    decoder = json.JSONDecoder()
    for message in messages:
        text = text_of(message)
        for m in re.finditer(r"\{", text):
            try:
                value, _ = decoder.raw_decode(text[m.start():])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict) and value:
                if value.get("type") == "object" and "properties" in value:   # 提示词里给的是一份 Schema
                    value = from_schema(value, value)
                return json.dumps(value, ensure_ascii=False)
    return "{}"


def argument_for(name: str, schema: dict, said: str, root: dict) -> object:
    """给工具的一个参数编一个值：尽量从用户的话里取。"""
    if schema.get("type") not in (None, "string") or "enum" in schema:
        return from_schema(schema, root, said)
    low = name.lower()
    if "id" in low:
        m = re.search(r"[A-Za-z]*\d{3,}", said)
        if m:
            return m.group(0)
    if any(k in low for k in ("path", "file", "name")):
        m = re.search(r"[\w\-./]+\.[A-Za-z]{2,5}", said)
        if m:
            return m.group(0)
    if "expr" in low:
        m = re.search(r"\d[\d\s.+\-*/()]*\d", said)
        if m:
            return m.group(0).strip()
    if any(k in low for k in ("command", "cmd")):
        return "echo hello"
    return said[:60] or "示例"


def heuristic(body: dict) -> tuple[str, list[tuple[str, str]]]:
    messages = body.get("messages") or []
    last = messages[-1] if messages else {}
    said = next((text_of(m) for m in reversed(messages) if m.get("role") == "user"), "")
    tools = body.get("tools") or []
    if tools and body.get("tool_choice") != "none" and last.get("role") != "tool":
        def score(tool: dict) -> float:
            fn = tool.get("function", {})
            return overlap(said, fn.get("name", "") + fn.get("description", ""))
        fn = max(tools, key=score).get("function", {})
        params = fn.get("parameters") or {}
        args = {k: argument_for(k, v, said, params) for k, v in params.get("properties", {}).items()}
        return "", [(fn.get("name", ""), json.dumps(args, ensure_ascii=False))]
    if last.get("role") == "tool":
        return "（假模型）根据工具的结果回答：" + text_of(last)[:80], []
    fmt = body.get("response_format") or {}
    if fmt.get("type") == "json_schema":
        schema = fmt.get("json_schema", {}).get("schema", {})
        return json.dumps(from_schema(schema, schema, said), ensure_ascii=False), []
    if fmt.get("type") == "json_object":
        return example_json(messages), []
    return "（假模型）收到：" + said[:60], []


def cached_tokens(prompt: str) -> int:
    """模拟提示词缓存：和以前某一次请求的公共前缀超过 1024 个字符，就算命中。"""
    best = 0
    for old in PROMPTS:
        n = 0
        for a, b in zip(prompt, old):
            if a != b:
                break
            n += 1
        best = max(best, n)
    PROMPTS.append(prompt)
    return best if best >= 1024 else 0


def embed(text: str, dim: int) -> list[float]:
    vec = [0.0] * dim
    for g in grams(text):
        h = zlib.crc32(g.encode("utf-8"))
        vec[h % dim] += 1.0 if (h >> 16) & 1 else -1.0
    norm = sum(x * x for x in vec) ** 0.5 or 1.0
    return [x / norm for x in vec]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:   # 不往终端打访问日志
        pass

    def send_json(self, data: object, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def error(self, status: int, message: str, code: str = "invalid_request_error") -> None:
        self.send_json({"error": {"message": message, "type": code, "code": code}}, status)

    def do_GET(self) -> None:
        path = self.path.split("?")[0].rstrip("/")
        if path == "/__calls":
            with LOCK:
                self.send_json(CALLS)
        elif path.endswith("/models"):
            self.send_json({"object": "list", "data": [{"id": "fake-model", "object": "model"}]})
        else:
            self.error(404, f"没有这个地址：{self.path}")

    def do_POST(self) -> None:
        global SCRIPT
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self.error(400, "请求体不是合法的 JSON")
        path = self.path.split("?")[0].rstrip("/")
        if path == "/__script":
            with LOCK:
                SCRIPT = body.get("items")
                if body.get("clear_calls", True):
                    CALLS.clear()
            return self.send_json({"ok": True})
        if path.endswith("/chat/completions"):
            return self.chat(body)
        if path.endswith("/embeddings"):
            return self.embeddings(body)
        if "rerank" in path:
            return self.rerank(body)
        self.error(404, f"没有这个地址：{self.path}")

    # ------------------------------------------------------------------ 对话
    def chat(self, body: dict) -> None:
        global COUNTER
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages or not body.get("model"):
            return self.error(400, "model 和 messages 是必填的")
        with LOCK:
            COUNTER += 1
            number = COUNTER
            CALLS.append(body)
            scripted = None
            if SCRIPT is not None:
                if not SCRIPT:
                    return self.error(500, "假模型的脚本用完了：代码多调用了一次模型", "script_exhausted")
                scripted = SCRIPT.pop(0)
                if callable(scripted):
                    scripted = scripted(body)
            prompt = json.dumps(messages, ensure_ascii=False)
            cached = cached_tokens(prompt)
        if scripted is not None:
            if scripted.get("status"):
                return self.error(scripted["status"], scripted.get("content") or "假模型按脚本返回的错误", "scripted_error")
            content = scripted.get("content") or ""
            calls = [tuple(c) for c in scripted.get("tool_calls") or []]
            prompt_tokens, completion_tokens = scripted.get("usage") or (100, 20)
        else:
            content, calls = heuristic(body)
            prompt_tokens, completion_tokens = max(1, len(prompt)), max(1, len(content) + sum(len(a) for _, a in calls))
        finish = "tool_calls" if calls else "stop"
        limit = body.get("max_tokens") or body.get("max_completion_tokens")
        if limit and not calls and len(content) > limit:
            content, finish, completion_tokens = content[:limit], "length", limit
        tool_calls = [
            {"id": f"call_{number}_{i}", "type": "function", "function": {"name": name, "arguments": arguments}}
            for i, (name, arguments) in enumerate(calls)
        ]
        usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "prompt_tokens_details": {"cached_tokens": min(cached, prompt_tokens)},
        }
        base = {"id": f"chatcmpl-fake-{number}", "created": int(time.time()), "model": body["model"]}
        if not body.get("stream"):
            message = {"role": "assistant", "content": content or None if tool_calls else content}
            if tool_calls:
                message["tool_calls"] = tool_calls
            return self.send_json({
                **base, "object": "chat.completion",
                "choices": [{"index": 0, "message": message, "finish_reason": finish, "logprobs": None}],
                "usage": usage,
            })
        self.stream(base, content, tool_calls, finish, usage, body)

    def stream(self, base: dict, content: str, tool_calls: list[dict], finish: str, usage: dict, body: dict) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def emit(delta: dict | None, finish_reason: str | None = None, extra: dict | None = None) -> None:
            chunk = {**base, "object": "chat.completion.chunk",
                     "choices": [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": finish_reason}]}
            chunk.update(extra or {})
            self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.flush()

        try:
            time.sleep(0.05)                      # 首 token 之前的等待
            emit({"role": "assistant", "content": ""})
            for i in range(0, len(content), 3):   # 每块三个字
                time.sleep(0.005)
                emit({"content": content[i:i + 3]})
            for i, call in enumerate(tool_calls):  # 工具调用：先发名字，参数分几块发
                args = call["function"]["arguments"]
                emit({"tool_calls": [{"index": i, "id": call["id"], "type": "function",
                                      "function": {"name": call["function"]["name"], "arguments": ""}}]})
                for j in range(0, len(args), 8):
                    emit({"tool_calls": [{"index": i, "function": {"arguments": args[j:j + 8]}}]})
            emit({}, finish)
            if (body.get("stream_options") or {}).get("include_usage"):
                emit(None, extra={"usage": usage})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionError):
            pass                                  # 客户端中途断开

    # ------------------------------------------------------------------ 向量和重排
    def embeddings(self, body: dict) -> None:
        inputs = body.get("input")
        if isinstance(inputs, str):
            inputs = [inputs]
        if not isinstance(inputs, list) or not inputs:
            return self.error(400, "input 是必填的")
        if len(inputs) > EMBED_BATCH_LIMIT:
            return self.error(400, f"一次最多 {EMBED_BATCH_LIMIT} 条，收到了 {len(inputs)} 条")
        dim = int(body.get("dimensions") or 1024)
        self.send_json({
            "object": "list", "model": body.get("model", "fake-embed"),
            "data": [{"object": "embedding", "index": i, "embedding": embed(str(t), dim)} for i, t in enumerate(inputs)],
            "usage": {"prompt_tokens": sum(len(str(t)) for t in inputs), "total_tokens": sum(len(str(t)) for t in inputs)},
        })

    def rerank(self, body: dict) -> None:
        payload = body.get("input") or body            # 百炼的原生接口把 query 和 documents 放在 input 里
        params = body.get("parameters") or body
        query, documents = payload.get("query", ""), payload.get("documents") or []
        scored = sorted(((overlap(query, str(d)), i) for i, d in enumerate(documents)), reverse=True)
        top_n = params.get("top_n") or len(scored)
        results = [{"index": i, "relevance_score": round(s, 4)} for s, i in scored[:top_n]]
        if params.get("return_documents"):
            for r in results:
                r["document"] = {"text": str(documents[r["index"]])}
        self.send_json({"output": {"results": results}, "results": results,
                        "usage": {"total_tokens": len(query) + sum(len(str(d)) for d in documents)},
                        "request_id": "fake-rerank"})


def set_script(base_url: str, items: list[dict] | None) -> None:
    """设定接下来每一次对话调用要返回什么。items 是 None 时恢复成按规则回答。

    每一项是 {"content": "...", "tool_calls": [[工具名, 参数的 JSON 字符串], ...], "usage": [输入, 输出]}，
    或者 {"status": 429, "content": "错误信息"}。base_url 是带 /v1 的地址。
    """
    import urllib.request

    root = base_url.rstrip("/").removesuffix("/v1").removesuffix("/compatible-mode")
    req = urllib.request.Request(root + "/__script", data=json.dumps({"items": items}).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def get_calls(base_url: str) -> list[dict]:
    import urllib.request

    root = base_url.rstrip("/").removesuffix("/v1").removesuffix("/compatible-mode")
    return json.loads(urllib.request.urlopen(root + "/__calls", timeout=10).read())


def start(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """在后台线程里启动服务，返回（服务对象，接口地址）。port 是 0 时由系统挑一个空闲的端口。

    地址的结尾是 /compatible-mode/v1，和百炼的一样，这样笔记里按百炼的地址拼重排接口的代码不用改。
    """
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/compatible-mode/v1"


def main() -> None:
    parser = argparse.ArgumentParser(description="假的 OpenAI 兼容服务")
    parser.add_argument("--port", type=int, default=18765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"假模型服务在 http://127.0.0.1:{args.port}/compatible-mode/v1", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
