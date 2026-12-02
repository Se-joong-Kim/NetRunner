"""장애를 넣기 전 정상 상태의 왕복·DNS·HTTP 시간을 잰다(#119).

심판이 라운드마다 정상 확인 직후, 주입 전에 부른다. 결과는
RoundBrief.normal로 그 라운드의 진단기에 넘어간다. 모든 방식이 같은
항목을 같은 절차로 받지만, 값은 라운드마다 따로 잰 것이다(#129).
검사는 진단기와 따로 만든 도구 창구로 하므로 진단기의 검사 기록과
한도에 들어가지 않는다.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from .contracts import NormalReading
from .probe_output import read_curl, read_dig, read_ping
from .toolbox import Toolbox

# 정상값 측정에 쓰는 검사 도구. 심판이 이 묶음으로 창구를 연다.
NORMAL_TOOLS = frozenset({"dig", "curl", "ping"})
NORMAL_PING_COUNT = 5


def _output(tools: Toolbox, tool: str, args: dict) -> str | None:
    view = tools.call(tool, args)
    return view.output if view.probe_id else None


def measure_normal(tools: Toolbox, target_url: str) -> NormalReading:
    """대상 URL의 정상 상태 값을 잰다. 재지 못한 값은 None으로 둔다."""
    host = urlsplit(target_url).hostname or ""
    primary = _output(tools, "dig", {"domain": host, "server": "dns"})
    alt = _output(tools, "dig", {"domain": host, "server": "alt_dns"})
    web = _output(tools, "curl", {"url": target_url})

    p = read_dig(primary) if primary is not None else None
    a = read_dig(alt) if alt is not None else None
    # 방식 A와 같이 DNS가 알려 준 주소로 경로를 잰다. 없으면 이름으로 잰다.
    addresses = (a and a.addresses) or (p and p.addresses) or frozenset()
    path_host = min(addresses) if addresses else host
    ping = _output(tools, "ping", {"host": path_host, "count": NORMAL_PING_COUNT})

    w = read_curl(web) if web is not None else None
    finished = w is not None and w.exit_code == 0
    return NormalReading(
        ping_ms=read_ping(ping).avg_ms if ping is not None else None,
        dns_ms=p.query_ms if p else None,
        alt_dns_ms=a.query_ms if a else None,
        lookup_ms=round(w.lookup_s * 1000, 3) if finished else None,
        connect_ms=round(w.connect_s * 1000, 3) if finished else None,
        total_ms=round(w.total_s * 1000, 3) if finished else None,
    )
