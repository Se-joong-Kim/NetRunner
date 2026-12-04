"""GLM 호출 연결부. opencode CLI를 subprocess로 불러 텍스트 응답을 받는다.

Breaker와 Diagnoser가 같은 함수를 쓴다. 호출 실패는 CompletionError로
올리고, 재시도와 프롬프트 구성은 호출하는 쪽이 맡는다. 샌드박스 설정은
config/opencode_sandbox.json을 쓰며, 실행 디렉터리를 프로젝트 루트로 맞춰야
상대 경로 권한이 맞는다.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from .child_env import child_environment
from .completion import CompletionError
from .contracts import Limits

DEFAULT_MODEL = "opencode-go/glm-5.3-flash"
DEFAULT_AGENT = "netrunner"
# 한 번의 호출 제한 시간은 라운드 시간 한도와 같다(진단 라운드의 max_seconds).
DEFAULT_TIMEOUT = float(Limits().max_seconds)

Runner = Callable[..., subprocess.CompletedProcess]


@dataclass(frozen=True)
class OpencodeComplete:
    """프롬프트를 받아 GLM 응답 문자열을 돌려주는 호출 함수."""

    binary: str
    root: Path
    config: Path
    model: str = DEFAULT_MODEL
    agent: str = DEFAULT_AGENT
    timeout: float = DEFAULT_TIMEOUT
    run: Runner = subprocess.run

    def __call__(self, prompt: str) -> str:
        """프롬프트를 보내고 응답 문자열을 돌려준다. 실패는 CompletionError."""
        argv = [
            self.binary,
            "run",
            "--standalone",
            "--agent",
            self.agent,
            "-m",
            self.model,
            "--format",
            "json",
            "--archived",
        ]
        env = child_environment(os.environ, {"OPENCODE_CONFIG": str(self.config.resolve())})
        try:
            proc = self.run(
                argv,
                input=prompt,
                capture_output=True,
                text=True,
                cwd=self.root,
                env=env,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as e:
            raise CompletionError(f"opencode 시간 초과({self.timeout:g}초)") from e
        except OSError as e:
            raise CompletionError(f"opencode 실행 실패: {e}") from e
        if proc.returncode != 0:
            detail = _failure_detail(proc.stdout or "", proc.stderr or "")[:300]
            raise CompletionError(f"opencode 종료 코드 {proc.returncode}: {detail}")
        return extract_text(proc.stdout)


def extract_text(stdout: str) -> str:
    """응답 문자열을 모은다. 입력은 --format json 출력(줄마다 이벤트 하나)이다.

    이벤트가 error면 그 메시지로 CompletionError를 낸다. JSON 객체가 아닌
    줄은 무시한다. 응답이 비어 있으면 CompletionError다.
    """
    parts: list[str] = []
    for event in _events(stdout):
        kind = event.get("type")
        if kind == "error":
            raise CompletionError(_error_text(event))
        if kind == "text":
            parts.append(str(event.get("part", {}).get("text", "")))
    text = "".join(parts).strip()
    if not text:
        raise CompletionError("모델 응답이 비어 있음")
    return text


def _events(stdout: str) -> Iterator[dict]:
    """--format json 출력의 JSON 객체 이벤트를 차례로 낸다."""
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def _error_text(event: dict) -> str:
    return f"모델 오류: {event.get('error')}"


def _failure_detail(stdout: str, stderr: str) -> str:
    """종료 코드가 0이 아닐 때의 이유를 고른다.

    opencode 2.3.0은 run --format json에서 실패 이유를 stdout의 error
    이벤트로 낸다(#52). 그 이벤트가 있으면 그것을, 없으면 stderr를 쓴다.
    """
    for event in _events(stdout):
        if event.get("type") == "error":
            return _error_text(event)
    return stderr.strip()
