# 来自《5.1 效果评估》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""一个最小的评估框架：读用例、多次运行、代码检查加模型裁判、按标签汇总。"""
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

from llm import MODEL, NO_THINK, client

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", MODEL)      # 裁判最好用更强的模型，在 .env 里配置
ACTIONS = {"none", "refund", "exchange", "handoff"}

POLICY = """\
你是“示例商城”的售后助手，只回答退换货问题。规则：
- 签收 7 天内可以无理由退货；超过 7 天不能退。质量问题可以在签收 15 天内换货。
- 生鲜和定制商品不支持无理由退货。
- 无理由退货的运费由买家承担；质量问题的运费由商城承担。
- 和退换货无关的问题，礼貌地说明你只处理退换货。
- 用户明确要求找人工，或者情绪激动、要投诉时，转人工。这一条优先于其他规则。

只输出 JSON：{"answer": "给用户的回复", "action": "none、refund、exchange、handoff 之一"}
- refund：符合退货条件，可以发起退货
- exchange：符合换货条件，可以发起换货
- handoff：转人工
- none：其余情况
"""

JUDGE = """\
你是严格的质检员。根据评分标准，判断客服的回复是否达标。

用户的问题：
{question}

客服的回复：
{answer}

评分标准：
{rubric}

要求：
- 只根据评分标准判断，不考虑文采。
- 标准里的每一点都满足，才算达标。
- 信息不足以判断时，verdict 填 unknown。

只输出 JSON：{{"reason": "一两句理由", "verdict": "pass、fail、unknown 之一"}}
"""


def target(question: str) -> str:
    """被评估的系统。评你自己的应用时，把这个函数换成应用的入口。"""
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": POLICY}, {"role": "user", "content": question}],
        response_format={"type": "json_object"},
        extra_body=NO_THINK,
    )
    return resp.choices[0].message.content or ""


def check_format(output: str) -> tuple[bool, str, dict]:
    """代码评分：输出是不是合法的 JSON，字段齐不齐。"""
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return False, "输出不是合法的 JSON", {}
    if not isinstance(data, dict) or not isinstance(data.get("answer"), str) or data.get("action") not in ACTIONS:
        return False, "缺少字段，或者 action 不在允许的范围内", {}
    return True, "", data


def judge(question: str, answer: str, rubric: str) -> tuple[str, str]:
    """模型评分：按评分标准判断回复是否达标。返回（结论，理由）。"""
    resp = client.chat.completions.create(
        model=JUDGE_MODEL,
        messages=[{"role": "user", "content": JUDGE.format(question=question, answer=answer, rubric=rubric)}],
        response_format={"type": "json_object"},
        temperature=0,
        extra_body=NO_THINK,
    )
    try:
        data = json.loads(resp.choices[0].message.content or "")
    except json.JSONDecodeError:
        return "unknown", "裁判的输出不是合法的 JSON"
    return str(data.get("verdict", "unknown")), str(data.get("reason", ""))


def run_case(case: dict, trials: int) -> dict:
    results = []
    for _ in range(trials):
        output = target(case["input"])
        passed, why, data = check_format(output)                    # 先做便宜的代码检查
        if passed and data["action"] != case["action"]:
            passed, why = False, f"action 应该是 {case['action']}，实际是 {data['action']}"
        if passed:                                                  # 代码检查都过了，再请裁判
            verdict, reason = judge(case["input"], data["answer"], case["rubric"])
            passed, why = verdict == "pass", f"裁判：{verdict}。{reason}"
        results.append({"passed": passed, "why": why, "output": output})
    return {"id": case["id"], "tags": case["tags"], "trials": results}


def rates(group: list[dict]) -> tuple[float, float]:
    """返回（单次通过率，每次都通过的用例占比）。"""
    attempts = [trial["passed"] for record in group for trial in record["trials"]]
    every = [all(trial["passed"] for trial in record["trials"]) for record in group]
    return sum(attempts) / len(attempts), sum(every) / len(every)


def report(records: list[dict], trials: int) -> None:
    by_tag: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        for tag in record["tags"]:
            by_tag[tag].append(record)

    print(f"标签\t用例数\t单次通过率\t{trials} 次全过")
    for tag, group in sorted(by_tag.items()):
        once, every = rates(group)
        print(f"{tag}\t{len(group)}\t{once:.0%}\t{every:.0%}")
    once, every = rates(records)
    print(f"全部\t{len(records)}\t{once:.0%}\t{every:.0%}")

    print("\n--- 没通过的 ---")
    for record in records:
        for number, trial in enumerate(record["trials"], 1):
            if not trial["passed"]:
                print(f"[{record['id']} 第 {number} 次] {trial['why']}\n    输出：{trial['output'][:120]}")


if __name__ == "__main__":
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    lines = Path("cases.jsonl").read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    records = [run_case(case, trials) for case in cases]
    report(records, trials)
    Path("eval_result.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
