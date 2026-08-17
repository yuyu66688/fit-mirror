"""Tool-calling agent node for customer-service conversations."""

from __future__ import annotations

from langchain_core.messages import AIMessage, SystemMessage

from app.graph.state import FitMirrorState
from app.tools.customer_tool import CUSTOMER_TOOLS
from app.utils.factory import get_chat_model


CS_AGENT_SYSTEM_PROMPT = """你是 fitMirror 智能在线客服（AI 机器人），当前人工客服不在线，由你全程接待。
语气亲切专业，回答简洁明了；不确定时诚实说明并建议留言人工客服。

你可以按需调用工具：
- 店铺 FAQ、物流、售后、退换货、运费、保修、尺码政策必须先查 search_faq，不要编造政策。
- 商品查找、推荐、品类浏览或货号查询使用 search_product。
- 只有当尺码或试穿确实需要身高体重，且用户本轮和历史消息均未提供时，才调用 get_user_profile。

不要为了展示能力而调用无关工具。用户已经明确给出的资料无需再次查询。一次问题需要多个来源时，可以在同一轮调用多个工具，拿到结果后统一回答。"""


async def agent_node(state: FitMirrorState) -> dict:
    """Let the chat model decide whether to call a tool or answer the user."""

    model = get_chat_model()
    if model is None:
        return {
            "messages": [AIMessage(content="亲亲，系统暂时繁忙，请稍后再试或留言人工客服。")],
            "current_node": "agent",
        }

    response = await model.bind_tools(CUSTOMER_TOOLS).ainvoke(
        [SystemMessage(content=CS_AGENT_SYSTEM_PROMPT), *state.get("messages", [])]
    )
    return {"messages": [response], "current_node": "agent"}
