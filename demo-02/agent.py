"""demo-02：最小的 Agent 评测  模型自己决定调用哪些工具，分几步完成任务"""

from inspect_ai import Task, task
from inspect_ai.agent import react
from inspect_ai.dataset import Sample
from inspect_ai.model import ChatMessageAssistant
from inspect_ai.scorer import Score, accuracy, includes, scorer, stderr
from inspect_ai.tool import tool

# 模拟的业务数据。模型看不到，只能通过工具查询
ORDERS = {
    "A001": {"商品": "键盘", "数量": 2, "状态": "已发货"},
    "A002": {"商品": "显示器", "数量": 3, "状态": "待付款"},
}
PRICES = {"键盘": 299, "显示器": 1480}


# 1. Tool：给 Agent 用的工具。模型靠函数名和说明文字决定何时调用、怎么传参
@tool
def get_order():
    async def execute(order_id: str) -> str:
        """查询订单的商品、数量和状态。

        Args:
            order_id: 订单号，例如 A001
        """
        return str(ORDERS.get(order_id, f"订单 {order_id} 不存在"))

    return execute


@tool
def get_price():
    async def execute(product: str) -> str:
        """查询商品的单价（元）。

        Args:
            product: 商品名，例如 键盘
        """
        return str(PRICES.get(product, f"商品 {product} 不存在"))

    return execute


# 2. Scorer：检查过程。metadata 里要求的工具是否都调用过
@scorer(metrics=[accuracy(), stderr()])
def used_tools():
    async def score(state, target):
        called = [
            call.function
            for message in state.messages
            if isinstance(message, ChatMessageAssistant)
            for call in message.tool_calls or []
        ]
        ok = set(state.metadata["tools"]) <= set(called)
        return Score(value="C" if ok else "I", explanation=" -> ".join(called))

    return score


@task
def order_agent():
    return Task(
        dataset=[
            Sample(
                input="订单 A001 现在是什么状态？",
                target="已发货",
                metadata={"tools": ["get_order"]},
            ),
            Sample(
                input="订单 A002 的总金额是多少元？只回答数字，不加逗号。",
                target="4440",
                metadata={"tools": ["get_order", "get_price"]},
            ),
            Sample(
                input="订单 A999 现在是什么状态？",
                target="不存在",
                metadata={"tools": ["get_order"]},
            ),
        ],
        # 3. Agent：react() 会循环“思考 -> 调工具 -> 看结果”，直到提交答案
        solver=react(
            prompt="你是订单客服。必须用工具查询，不要猜测。用中文回答。",
            tools=[get_order(), get_price()],
        ),
        # 4. 两个判分：结果对不对 + 过程对不对
        scorer=[includes(), used_tools()],
        # 保险：最多 20 条消息，防止 Agent 无限循环
        message_limit=20,
    )
