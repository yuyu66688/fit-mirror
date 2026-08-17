"""Focused tests for the customer-service tool-calling graph."""

from __future__ import annotations

import unittest
from asyncio import Lock
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.graph.cs_graph import build_cs_graph
from app.tools.customer_tool import get_user_profile, search_faq, search_product


class _Profile:
    height_cm = 173
    weight_kg = 55


class _Db:
    def __init__(self):
        self.requested_user_id = None

    async def get(self, _model, user_id):
        self.requested_user_id = user_id
        return _Profile()


class _ProfileCallingModel:
    def __init__(self):
        self.calls = 0

    def bind_tools(self, tools):
        self.bound_tool_names = [item.name for item in tools]
        return self

    async def ainvoke(self, messages):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[{"name": "get_user_profile", "args": {}, "id": "profile-1"}],
            )
        tool_message = next(message for message in reversed(messages) if isinstance(message, ToolMessage))
        self.tool_result = tool_message.content
        return AIMessage(content="已根据档案提供尺码建议。")


class _MultiToolCallingModel:
    def __init__(self):
        self.calls = 0

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": "search_product", "args": {"query": "白色夏装"}, "id": "product-1"},
                    {"name": "search_faq", "args": {"query": "七天无理由退货"}, "id": "faq-1"},
                ],
            )
        self.tool_names = {
            message.name for message in messages if isinstance(message, ToolMessage)
        }
        return AIMessage(content="已整合商品和退货政策。")


class CustomerAgentGraphTests(unittest.IsolatedAsyncioTestCase):
    def test_runtime_parameters_are_hidden_from_tool_schemas(self):
        self.assertEqual(search_faq.args, {"query": {"title": "Query", "type": "string"}})
        self.assertEqual(search_product.args, {"query": {"title": "Query", "type": "string"}})
        self.assertEqual(get_user_profile.args, {})

    async def test_tool_result_returns_to_agent_with_trusted_context(self):
        db = _Db()
        model = _ProfileCallingModel()
        with patch("app.graph.nodes.customer_agent.get_chat_model", return_value=model):
            result = await build_cs_graph().ainvoke(
                {"messages": [HumanMessage(content="我适合什么尺码？")]},
                context={"db": db, "db_lock": Lock(), "user_id": "current-user"},
            )

        self.assertEqual(db.requested_user_id, "current-user")
        self.assertIn("173", model.tool_result)
        self.assertEqual(result["messages"][-1].content, "已根据档案提供尺码建议。")
        self.assertTrue(any(isinstance(message, ToolMessage) for message in result["messages"]))

    async def test_multiple_tool_calls_return_in_the_same_agent_loop(self):
        model = _MultiToolCallingModel()
        catalog = {
            "total": 1,
            "items": [
                {
                    "id": "sku-1",
                    "sku_code": "TOP-001",
                    "name": "白色短袖上衣",
                    "category": "女装/上衣",
                    "style": "清爽",
                    "status": "ready",
                    "image_url": "/api/sku/sku-1/image",
                }
            ],
        }
        with (
            patch("app.graph.nodes.customer_agent.get_chat_model", return_value=model),
            patch("app.tools.customer_tool.build_catalog", new=AsyncMock(return_value=catalog)),
            patch(
                "app.tools.customer_tool.RagService.aquery",
                new=AsyncMock(return_value="支持七天无理由退货。"),
            ),
        ):
            result = await build_cs_graph().ainvoke(
                {"messages": [HumanMessage(content="推荐白色夏装，并说明退货政策")]},
                context={"db": _Db(), "db_lock": Lock(), "user_id": "current-user"},
            )

        self.assertEqual(model.tool_names, {"search_product", "search_faq"})
        self.assertEqual(result["messages"][-1].content, "已整合商品和退货政策。")


if __name__ == "__main__":
    unittest.main()
