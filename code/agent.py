# 来自《4.1 Agent循环与工具》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""一个最小但完整的 Agent：工具注册、循环、预算、重复检测、运行记录。"""
import json
import time
from dataclasses import dataclass
from typing import Any, Callable

from llm import MODEL, NO_THINK, client


def params(**props: dict) -> dict:
    """生成参数的 JSON Schema。为了少写样板，所有参数都是必填的。"""
    return {"type": "object", "properties": props, "required": list(props)}


def error(message: str) -> str:
    return json.dumps({"error": message}, ensure_ascii=False)


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict                    # JSON Schema
    func: Callable[..., Any]
    needs_confirm: bool = False         # 会改变外部状态的工具，执行前要人确认

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


@dataclass
class Step:
    """一次工具调用的记录。"""
    turn: int
    tool: str
    arguments: str
    result: str
    seconds: float


class Agent:
    def __init__(
        self, system: str, tools: list[Tool], max_turns: int = 12, max_tokens: int = 60_000, max_repeats: int = 2
    ):
        self.system = system
        self.tools = {tool.name: tool for tool in tools}
        self.max_turns = max_turns
        self.max_tokens = max_tokens      # 整个任务的 token 预算
        self.max_repeats = max_repeats    # 一模一样的调用最多执行几次
        self.steps: list[Step] = []
        self.tokens_used = 0

    def _execute(self, name: str, arguments: str) -> str:
        """执行一个工具。任何错误都变成给模型看的文字，不让异常中断循环。"""
        tool = self.tools.get(name)
        if tool is None:
            return error(f"没有名为 {name} 的工具。可用的工具：{list(self.tools)}")
        try:
            args = json.loads(arguments or "{}")
        except json.JSONDecodeError as e:
            return error(f"参数不是合法的 JSON：{e}")
        if tool.needs_confirm:
            answer = input(f"Agent 想执行 {name}({arguments[:200]})，同意吗？(y/n) ")
            if answer.strip().lower() != "y":
                return error("用户拒绝了这次操作。不要重试，向用户说明情况。")
        try:
            result = tool.func(**args)
        except Exception as e:
            return error(f"{type(e).__name__}: {e}")
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        if len(text) > 4000:              # 工具结果太长就截断，并且告诉模型被截断了
            text = text[:4000] + f"\n……（结果共 {len(text)} 个字符，后面的已截断）"
        return text

    def run(self, task: str) -> str:
        messages: list = [{"role": "system", "content": self.system}, {"role": "user", "content": task}]
        seen: dict[tuple[str, str], int] = {}       # 每个“工具 + 参数”出现过几次
        schemas = [tool.schema() for tool in self.tools.values()]

        for turn in range(1, self.max_turns + 1):
            resp = client.chat.completions.create(model=MODEL, messages=messages, tools=schemas, extra_body=NO_THINK)
            self.tokens_used += resp.usage.total_tokens
            message = resp.choices[0].message
            messages.append(message)

            if not message.tool_calls:
                return message.content or ""
            if self.tokens_used > self.max_tokens:
                return f"已停止：用了 {self.tokens_used} 个 token，超过预算 {self.max_tokens}。"

            for call in message.tool_calls:
                name, arguments = call.function.name, call.function.arguments
                seen[(name, arguments)] = seen.get((name, arguments), 0) + 1
                start = time.perf_counter()
                if seen[(name, arguments)] > self.max_repeats:     # 默认：一模一样的调用出现第三次，不再执行
                    result = error("这个调用已经重复多次，结果不会变。换一种做法，或者直接告诉用户做不到。")
                else:
                    result = self._execute(name, arguments)
                self.steps.append(Step(turn, name, arguments, result, time.perf_counter() - start))
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

        return f"已停止：超过最大轮数 {self.max_turns}，任务没有完成。"
