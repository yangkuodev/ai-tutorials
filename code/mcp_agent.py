# 来自《4.3 MCP协议》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""把 MCP server 的工具接到大模型上。MCP 负责发现和调用工具，函数调用负责让模型选工具。"""
import asyncio
import json
import sys

from mcp import Client, StdioServerParameters
from openai import AsyncOpenAI

from llm import API_KEY, BASE_URL, MODEL, NO_THINK

llm = AsyncOpenAI(api_key=API_KEY, base_url=BASE_URL)


def to_openai_tool(tool) -> dict:
    """MCP 的工具定义 -> 函数调用的工具定义。字段几乎一一对应。"""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description or "",
            "parameters": tool.input_schema,
        },
    }


def text_of(result) -> str:
    """把 MCP 的工具结果变成给模型看的字符串。"""
    text = "\n".join(block.text for block in result.content if hasattr(block, "text"))
    return f"工具执行出错：{text}" if result.is_error else text


async def main(question: str) -> None:
    server = StdioServerParameters(command=sys.executable, args=["mcp_server.py"])
    async with Client(server) as mcp_client:          # Client 会把 server 作为子进程启动起来
        listed = await mcp_client.list_tools()
        tools = [to_openai_tool(tool) for tool in listed.tools]
        print("发现的工具：", [tool.name for tool in listed.tools])

        messages = [
            {"role": "system", "content": "你是电商客服助手。需要查询时使用工具，不要编造订单信息。"},
            {"role": "user", "content": question},
        ]
        for _ in range(6):
            resp = await llm.chat.completions.create(model=MODEL, messages=messages, tools=tools, extra_body=NO_THINK)
            message = resp.choices[0].message
            messages.append(message)
            if not message.tool_calls:
                print("助手：", message.content)
                return
            for call in message.tool_calls:
                result = await mcp_client.call_tool(call.function.name, json.loads(call.function.arguments))
                print(f"  [MCP] {call.function.name}({call.function.arguments}) 出错={result.is_error}")
                messages.append({"role": "tool", "tool_call_id": call.id, "content": text_of(result)})
        print("没能在限定的轮数内完成。")


asyncio.run(main("我的订单 202612250001 到哪了？"))
