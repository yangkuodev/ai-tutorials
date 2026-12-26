# 来自《0.3 环境准备与第一次调用》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""全部示例共用的配置：读环境变量，创建客户端。"""
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # 读取 .env 文件：先在 llm.py 所在的目录里找，找不到再一层层往上找

BASE_URL = os.environ["LLM_BASE_URL"]
API_KEY = os.environ["LLM_API_KEY"]
MODEL = os.environ.get("LLM_MODEL", "qwen3.8-flash")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "text-embedding-v4")

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

# 百炼的新模型默认开启“思考”：先在内部推理一段，再给出回答。
# 入门的例子先关掉它，这样更快、更省钱、输出更干净。
# enable_thinking 是百炼特有的参数，换成别家平台时这里是空字典，不产生影响。
NO_THINK = {"enable_thinking": False} if "aliyuncs.com" in BASE_URL else {}
