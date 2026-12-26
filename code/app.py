# 来自《5.5 部署与本地模型》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""2.1 的流式接口，补上线需要的东西：并发限制、输入校验、断开时取消、健康检查。"""
import asyncio
import json
import logging

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from openai import APIError, AsyncOpenAI
from pydantic import BaseModel, Field

from llm import API_KEY, BASE_URL, MODEL, NO_THINK

app = FastAPI()
aclient = AsyncOpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=60, max_retries=2)
limiter = asyncio.Semaphore(20)         # 同时最多 20 个请求在调用模型，多出来的排队
QUEUE_TIMEOUT = 5                       # 排队超过 5 秒，就让用户稍后再试


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


def sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/healthz")
async def healthz() -> dict:
    """给负载均衡和容器编排用的健康检查。"""
    return {"status": "ok"}


@app.post("/chat")
async def chat(req: ChatRequest, request: Request) -> StreamingResponse:
    async def event_stream():
        try:
            await asyncio.wait_for(limiter.acquire(), timeout=QUEUE_TIMEOUT)
        except asyncio.TimeoutError:
            yield sse({"error": "当前请求较多，请稍后再试"})
            return
        try:
            stream = await aclient.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": req.message}],
                stream=True,
                max_tokens=1000,
                extra_body=NO_THINK,
            )
            async for chunk in stream:
                if await request.is_disconnected():     # 用户关了页面：停止生成，不再花钱
                    await stream.close()
                    return
                if chunk.choices and chunk.choices[0].delta.content:
                    yield sse({"text": chunk.choices[0].delta.content})
            yield "data: [DONE]\n\n"
        except APIError:
            logging.exception("调用模型失败")            # 详细的错误记进日志，不显示给用户
            yield sse({"error": "服务暂时不可用，请稍后再试"})
        finally:
            limiter.release()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},     # 告诉 Nginx 不要缓冲这个响应
    )
