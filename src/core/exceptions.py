class SocialEvalError(Exception):
    pass


class IngestionError(SocialEvalError):
    pass


class KnowledgeError(SocialEvalError):
    pass


class EvaluationError(SocialEvalError):
    pass


class ProviderCallError(EvaluationError):
    def __init__(
        self,
        provider: str,
        message: str,
        *,
        raw_response: str | None = None,
        finish_reason: str | None = None,
    ):
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.raw_response = raw_response
        self.finish_reason = finish_reason


class ProviderResponseValidationError(ProviderCallError):
    """供应商已返回内容，但内容不符合结构化输出契约。"""

    def __init__(
        self,
        provider: str,
        message: str,
        *,
        raw_response: str,
        invalid_fields: tuple[str, ...] = (),
    ):
        super().__init__(provider, message, raw_response=raw_response)
        self.invalid_fields = invalid_fields


class ProviderTimeoutError(ProviderCallError):
    def __init__(self, provider: str, timeout: float):
        super().__init__(provider, f"Timed out after {timeout}s")
        self.timeout = timeout


class ProviderAuthError(ProviderCallError):
    """模型供应商凭据失败（401 / invalid_api_key）。

    通常意味着 API Key 过期、被吊销或欠费，需要运维介入更换密钥，
    而非论文内容或模型行为问题。与同步任务层的运维告警配合使用。
    """


class AuthError(SocialEvalError):
    pass


class NotFoundError(SocialEvalError):
    pass
