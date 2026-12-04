"""모델 호출 실패를 알리는 예외.

Breaker(`LLMBreaker`), Diagnoser(B, C 계열), 호출 모듈(`glm_client`)이
같이 쓴다. 어느 한쪽 모듈에 두면 다른 쪽이 그 모듈에 기대게 되므로
따로 둔다.
"""


class CompletionError(RuntimeError):
    """complete 함수가 호출에 실패했다(네트워크, API 오류, 응답 잘림 등)."""
