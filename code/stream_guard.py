# 来自《5.4 安全与合规》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""流式输出的审核：手里始终压着最后一小段不发，审过的才往外发。"""
from typing import Callable, Iterable, Iterator


def moderated_stream(chunks: Iterable[str], is_safe: Callable[[str], bool], hold: int = 20) -> Iterator[str]:
    buffer = ""         # 到目前为止收到的全文
    sent = 0            # 已经发给用户的长度
    for piece in chunks:
        buffer += piece
        if not is_safe(buffer):
            yield "\n[内容不符合规范，已停止生成]"
            return
        ready = len(buffer) - hold          # 最后 hold 个字符先不发，等后面的内容来了一起审
        if ready > sent:
            yield buffer[sent:ready]
            sent = ready
    yield buffer[sent:]                     # 正常结束：把压着的部分发出去


if __name__ == "__main__":
    BLOCKED = ["内部优惠码"]

    def is_safe(text: str) -> bool:
        return not any(word in text for word in BLOCKED)

    normal = ["您好，", "签收 7 天内", "可以无理由退货，", "运费由买家承担。"]
    risky = ["您好，这是我们的内", "部优惠码：", "SAVE50，", "请不要外传。"]     # 违规的词被切在了两块之间

    print("".join(moderated_stream(normal, is_safe)))
    print("".join(moderated_stream(risky, is_safe)))
