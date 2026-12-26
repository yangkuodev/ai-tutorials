# 来自《4.3 MCP协议》。这个文件是 tools/extract_code.py 从笔记里抽出来的，要改请改笔记。
"""一个 MCP server：把查订单和查物流暴露成 MCP 工具。"""
from mcp.server import MCPServer

mcp = MCPServer("shop")

ORDERS = {
    "202612250001": {"status": "已发货", "tracking_no": "SF1234567890", "items": ["手冲咖啡壶"]},
    "202612250002": {"status": "待付款", "tracking_no": None, "items": ["咖啡豆 500g"]},
}


@mcp.tool()
def get_order(order_id: str) -> dict:
    """按订单号查询订单的状态、商品和运单号。用户问订单情况时先调用它。

    order_id 是 12 位数字的订单号，例如 202612250001。
    """
    order = ORDERS.get(order_id)
    if order is None:
        # 抛出的异常会变成 isError 为 true 的工具结果，错误信息会交给模型
        raise ValueError(f"没有找到订单 {order_id}。订单号是 12 位数字，请向用户确认。")
    return order


@mcp.tool()
def get_logistics(tracking_no: str) -> dict:
    """按运单号查询包裹的当前位置和预计送达日期。运单号要先通过 get_order 得到。"""
    if tracking_no != "SF1234567890":
        raise ValueError(f"没有找到运单 {tracking_no}。")
    return {"location": "上海转运中心", "updated_at": "2026-12-25 09:30", "eta": "2026-12-26"}


@mcp.resource("shop://return-policy")
def return_policy() -> str:
    """退货政策全文。"""
    return "签收后 7 天内可以申请无理由退货，商品需保持完好。运费由买家承担。"


if __name__ == "__main__":
    mcp.run()      # 默认用 stdio。要用 HTTP 就写 mcp.run(transport="streamable-http")
