# 来自《2.1 调用模型API》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from openai import AsyncOpenAI
from pydantic import BaseModel

from llm import API_KEY, BASE_URL, MODEL, NO_THINK

app = FastAPI()
aclient = AsyncOpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=60)


class ChatRequest(BaseModel):
    message: str


@app.post("/chat")
async def chat(req: ChatRequest) -> StreamingResponse:
    async def event_stream():
        stream = await aclient.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": "你是一个说话简洁的助手。"},   # 系统提示词归后端管
                {"role": "user", "content": req.message},
            ],
            stream=True,
            extra_body=NO_THINK,
        )
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                payload = json.dumps({"text": chunk.choices[0].delta.content}, ensure_ascii=False)
                yield f"data: {payload}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
