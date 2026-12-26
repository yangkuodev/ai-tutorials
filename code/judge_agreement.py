# 来自《5.1 效果评估》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""比较裁判模型和人工标注：一致率、抓出不达标的能力、Cohen's kappa。"""


def agreement(human: list[bool], judge: list[bool]) -> dict[str, float]:
    """两个列表里，True 表示达标，False 表示不达标。"""
    n = len(human)
    both_pass = sum(h and j for h, j in zip(human, judge))
    both_fail = sum((not h) and (not j) for h, j in zip(human, judge))
    human_pass, judge_pass = sum(human), sum(judge)
    human_fail, judge_fail = n - human_pass, n - judge_pass

    observed = (both_pass + both_fail) / n
    # 两边各自随机判断时，碰巧一致的概率
    expected = (human_pass / n) * (judge_pass / n) + (human_fail / n) * (judge_fail / n)
    return {
        "一致率": observed,
        "不达标的召回率": both_fail / human_fail if human_fail else float("nan"),
        "不达标的精确率": both_fail / judge_fail if judge_fail else float("nan"),
        "kappa": (observed - expected) / (1 - expected) if expected < 1 else float("nan"),
    }


if __name__ == "__main__":
    # 正文里的例子：100 条，人工判 80 条达标、20 条不达标
    human = [True] * 80 + [False] * 20
    judge = [True] * 75 + [False] * 5 + [True] * 8 + [False] * 12
    for name, value in agreement(human, judge).items():
        print(f"{name}: {value:.2f}")
