"""실험망 검사 도구(dig, curl, ping)의 원본 출력에서 숫자와 상태를 읽는다.

방식 A 규칙(rule_diagnoser)과 심판의 정상값 측정(normal_reading)이 같은
해석을 쓰도록 한 곳에 둔다. 출력 형식은 실험망 클라이언트(alpine: dig
9.20, busybox ping, curl 8.14)를 따른다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class DigView:
    """dig 출력에서 쓰는 값."""

    status: str | None
    addresses: frozenset[str]
    query_ms: int | None
    timed_out: bool


@dataclass(frozen=True)
class CurlView:
    """curl 출력에서 쓰는 값."""

    exit_code: int | None
    http_code: int
    lookup_s: float
    connect_s: float
    location: str | None
    total_s: float = 0.0

    @property
    def resolved(self) -> bool:
        """이름 확인을 마쳤는지. 마치지 못하면 시간이 0으로 남는다."""
        return self.lookup_s > 0 or self.connect_s > 0


@dataclass(frozen=True)
class PingView:
    """ping 요약에서 쓰는 값."""

    sent: int
    received: int
    avg_ms: float | None


def read_dig(output: str) -> DigView:
    """DNS 질의(dig) 출력에서 응답 상태, A 레코드 주소, 질의 시간, 무응답을 읽는다."""
    status = re.search(r"status: (\w+)", output)
    query = re.search(r"Query time: (\d+) msec", output)
    return DigView(
        status.group(1) if status else None,
        frozenset(re.findall(r"(?m)^\S+\s+\d+\s+IN\s+A\s+(\d+\.\d+\.\d+\.\d+)\s*$", output)),
        int(query.group(1)) if query else None,
        status is None and bool(re.search(r"timed out|no servers could be reached", output)),
    )


def read_curl(output: str) -> CurlView:
    """HTTP 요청(curl) 출력의 -w 값과 -v 기록에서 쓰는 값을 읽는다."""

    def value(name: str) -> str | None:
        m = re.search(rf"{name}=([\d.]+)", output)
        return m.group(1) if m else None

    exit_code = value("exit_code")
    location = re.search(r"(?mi)^< location:\s*(\S+)", output)
    return CurlView(
        int(exit_code) if exit_code else None,
        int(value("http_code") or 0),
        float(value("time_namelookup") or 0),
        float(value("time_connect") or 0),
        location.group(1) if location else None,
        float(value("time_total") or 0),
    )


def read_ping(output: str) -> PingView:
    """왕복 확인(ping) 요약 줄에서 보낸 수, 받은 수, 평균 왕복 시간을 읽는다."""
    counts = re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received", output)
    rtt = re.search(r"min/avg/max(?:/mdev)? = [\d.]+/([\d.]+)/", output)
    sent, received = (int(counts.group(1)), int(counts.group(2))) if counts else (0, 0)
    return PingView(sent, received, float(rtt.group(1)) if rtt else None)
