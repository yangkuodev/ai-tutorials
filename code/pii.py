# 来自《5.4 安全与合规》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""可逆脱敏：发给模型之前，把个人信息换成占位符；拿到输出之后，再换回来。"""
import re

# 顺序有讲究：身份证号要排在银行卡号前面，否则 18 位的身份证号会被当成银行卡号
PATTERNS = {
    "ID": re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),                             # 身份证号：18 位
    "PHONE": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),                            # 手机号：11 位
    "EMAIL": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"),
    "CARD": re.compile(r"(?<!\d)\d{16,19}(?!\d)"),                               # 银行卡号：16 到 19 位
}


def mask(text: str) -> tuple[str, dict[str, str]]:
    """返回（脱敏后的文本，占位符到原值的映射）。同一个值出现多次，用同一个占位符。"""
    mapping: dict[str, str] = {}        # 占位符 -> 原值
    seen: dict[str, str] = {}           # 原值 -> 占位符
    counts: dict[str, int] = {}

    for kind, pattern in PATTERNS.items():

        def replace(match: re.Match, kind: str = kind) -> str:
            value = match.group(0)
            if value not in seen:
                counts[kind] = counts.get(kind, 0) + 1
                seen[value] = f"<{kind}_{counts[kind]}>"
                mapping[seen[value]] = value
            return seen[value]

        text = pattern.sub(replace, text)
    return text, mapping


def unmask(text: str, mapping: dict[str, str]) -> str:
    for placeholder, value in mapping.items():
        text = text.replace(placeholder, value)
    return text


if __name__ == "__main__":
    raw = (
        "我叫张三，手机 13800138000，身份证 11010519491231002X，邮箱 zhangsan@example.com。"
        "请帮我写一条修改收货电话的申请，新号码是 13900139000。"
    )
    masked, mapping = mask(raw)
    print("发给模型的：", masked)
    print("映射：", mapping)

    # 假设这是模型的回复。它只见过占位符
    reply = "已为您登记：收货电话由 <PHONE_1> 改为 <PHONE_2>，处理结果会发送到 <EMAIL_1>。"
    print("还原之后：", unmask(reply, mapping))
