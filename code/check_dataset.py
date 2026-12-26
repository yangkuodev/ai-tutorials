# 来自《5.6 何时该微调》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""检查微调的训练数据：格式、角色的顺序、重复、矛盾、长度，并且切出验证集。"""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path


def check_record(record: object) -> list[str]:
    """返回这一条数据的问题。没有问题就返回空列表。"""
    if not isinstance(record, dict) or not isinstance(record.get("messages"), list):
        return ["缺少 messages 列表"]
    messages = record["messages"]
    problems = []
    roles = []
    for m in messages:
        if not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant"):
            return ["消息的 role 不对"]
        if not isinstance(m.get("content"), str) or not m["content"].strip():
            problems.append(f"{m['role']} 的内容是空的")
        roles.append(m["role"])
    if "system" in roles[1:]:
        problems.append("system 只能出现在第一条")
    dialogue = [r for r in roles if r != "system"]
    if not dialogue or dialogue[-1] != "assistant":
        problems.append("最后一条必须是 assistant")
    if any(a == b for a, b in zip(dialogue, dialogue[1:])) or (dialogue and dialogue[0] != "user"):
        problems.append("user 和 assistant 必须交替出现，并且从 user 开始")
    return problems


def prompt_of(record: dict) -> str:
    """最后一条回答之前的全部内容，就是模型在训练时看到的输入。"""
    return json.dumps(record["messages"][:-1], ensure_ascii=False, sort_keys=True)


def main(path: str, val_ratio: float = 0.1) -> None:
    good: list[dict] = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as e:
            print(f"第 {number} 行：不是合法的 JSON（{e}）")
            continue
        problems = check_record(record)
        if problems:
            print(f"第 {number} 行：{'；'.join(problems)}")
        else:
            good.append(record)

    # 完全重复的样本，以及输入相同、回答不同的样本
    answers: dict[str, set[str]] = defaultdict(set)
    counts: Counter[str] = Counter()
    for record in good:
        answers[prompt_of(record)].add(record["messages"][-1]["content"])
        counts[json.dumps(record, ensure_ascii=False, sort_keys=True)] += 1
    duplicates = sum(n - 1 for n in counts.values() if n > 1)
    conflicts = sum(1 for replies in answers.values() if len(replies) > 1)

    lengths = sorted(sum(len(m["content"]) for m in record["messages"]) for record in good)
    systems = Counter(r["messages"][0]["content"] if r["messages"][0]["role"] == "system" else "（没有）" for r in good)

    print(f"\n合格的样本：{len(good)} 条")
    print(f"完全重复的：{duplicates} 条")
    print(f"输入相同、回答不同的：{conflicts} 组")
    if lengths:
        print(f"长度（字符）：最短 {lengths[0]}，中位数 {lengths[len(lengths) // 2]}，最长 {lengths[-1]}")
    print(f"系统提示词有 {len(systems)} 种")

    # 去重之后切分。同一个输入的样本要么都在训练集，要么都在验证集
    unique = list({json.dumps(r, ensure_ascii=False, sort_keys=True): r for r in good}.values())
    prompts = sorted({prompt_of(r) for r in unique})
    random.Random(42).shuffle(prompts)
    val_prompts = set(prompts[: max(1, int(len(prompts) * val_ratio))]) if len(prompts) > 1 else set()
    train = [r for r in unique if prompt_of(r) not in val_prompts]
    val = [r for r in unique if prompt_of(r) in val_prompts]
    for name, rows in (("train.jsonl", train), ("val.jsonl", val)):
        Path(name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"已写出 train.jsonl（{len(train)} 条）和 val.jsonl（{len(val)} 条）")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dataset.jsonl")
