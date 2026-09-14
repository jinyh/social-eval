import asyncio
import inspect
from abc import ABC, abstractmethod

from src.core.config import settings
from src.core.exceptions import ProviderTimeoutError
from src.evaluation.schemas import DimensionResult


class BaseProvider(ABC):
    model_name: str
    timeout: float = settings.provider_timeout

    async def generate_json_response(self, prompt: str) -> dict:
        raise NotImplementedError(f"{self.__class__.__name__} must implement generate_json_response")

    async def aclose(self) -> None:
        """关闭底层异步 HTTP 客户端（若存在）。

        各 Provider 在 __init__ 里创建 openai.AsyncOpenAI（内含 httpx.AsyncClient）。
        同步 Celery 任务用 asyncio.run() 每次新建并关闭事件循环；若客户端未在循环
        内关闭，循环关闭后客户端被 GC 时会触发 ``RuntimeError: Event loop is closed``
        噪声。在流水线结束前于循环内调用本方法可消除该噪声。best-effort，吞掉异常。
        """
        client = getattr(self, "_client", None)
        close = getattr(client, "close", None)
        if close is None:
            return
        try:
            result = close()
            if inspect.isawaitable(result):
                await result
        except Exception:
            pass

    async def call_with_timeout(self, coro):
        """包装异步调用，超时抛 ProviderTimeoutError"""
        try:
            return await asyncio.wait_for(coro, timeout=self.timeout)
        except asyncio.TimeoutError:
            raise ProviderTimeoutError(self.model_name, self.timeout)

    @abstractmethod
    async def evaluate_dimension(self, prompt: str) -> DimensionResult:
        """调用 AI 模型评估单个维度，返回结构化结果"""
