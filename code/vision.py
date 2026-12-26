# 来自《2.5 多模态》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
import base64
import mimetypes
import os
from pathlib import Path

from llm import MODEL, NO_THINK, client

# 默认模型如果提示不支持图片，把环境变量 VISION_MODEL 设成 qwen4-max
VISION_MODEL = os.environ.get("VISION_MODEL", MODEL)


def image_to_data_url(path: str) -> str:
    """把本地图片变成 Base64 的 data URL。"""
    mime = mimetypes.guess_type(path)[0] or "image/png"
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return f"data:{mime};base64,{data}"


def ask_image(image_url: str, question: str) -> str:
    resp = client.chat.completions.create(
        model=VISION_MODEL,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_url}},
                    {"type": "text", "text": question},
                ],
            }
        ],
        extra_body=NO_THINK,
    )
    print("token 用量：", resp.usage)
    return resp.choices[0].message.content or ""
