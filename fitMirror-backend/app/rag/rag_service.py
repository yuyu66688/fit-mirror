"""RAG 问答服务：向量检索知识库片段 → LLM 生成简洁客服回复。"""
import asyncio

from app.rag.milvus_store import search_documents
from app.utils.factory import get_chat_model, has_llm_configured


class RagService:
    """检索增强生成：先 search_documents 取 top-k 片段，再调用 LLM 组织回答。"""
    def query(self, question: str) -> str:
        docs = search_documents(question, k=3)
        if not docs:
            return "暂未找到相关知识库内容，请联系人工客服。"

        context = "\n\n".join(d["text"] for d in docs)
        if not has_llm_configured():
            return f"根据知识库：\n{context[:800]}"

        model = get_chat_model()
        if not model:
            return f"根据知识库：\n{context[:800]}"

        from langchain_core.messages import HumanMessage, SystemMessage

        resp = model.invoke([
            SystemMessage(content="你是客服助手，根据知识库内容简洁回答。"),
            HumanMessage(content=f"知识库：\n{context}\n\n问题：{question}"),
        ])
        return resp.content

    async def aquery(self, question: str) -> str:
        """在线程池中执行 RAG，避免阻塞 asyncio 事件循环。"""
        return await asyncio.to_thread(self.query, question)
