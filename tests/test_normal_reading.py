"""장애 주입 전 정상값 측정(#119)과 그 값을 쓰는 방식 A 규칙 테스트."""

from __future__ import annotations

from pathlib import Path

from netrunner import normal_reading
from netrunner.contracts import Diagnosis, Limits, NormalReading, RoundBrief, Scenario
from netrunner.faults import FAULTS
from netrunner.lab import MockLab
from netrunner.normal_reading import measure_normal
from netrunner.referee import Referee
from netrunner.rule_diagnoser import RuleDiagnoser
from netrunner.toolbox import Toolbox
from netrunner.tools import TOOLS
from netrunner.validate import LabInfo
from tests.test_rule_diagnoser import LAB, WEB, FakeLab, curl, dig, dig_timeout, ping

ROOT = Path(__file__).resolve().parent.parent
TARGET = "http://shop.lab/"


def normal_lab() -> FakeLab:
    return FakeLab(
        dig__dns=dig(ms=3),
        dig__alt_dns=dig("alt_dns", ms=2),
        ping=ping(rtts=(0.2, 0.4, 0.9)),
        curl=curl(lookup=0.004, connect=0.0051),
    )


# --- 측정


def test_measure_normal_reads_ping_dns_and_http_timings():
    lab = normal_lab()
    tools = Toolbox(lab, LAB, Limits(), frozenset({"dig", "curl", "ping"}))
    reading = measure_normal(tools, TARGET)
    assert reading == NormalReading(
        ping_ms=0.4, dns_ms=3, alt_dns_ms=2, lookup_ms=4.0, connect_ms=5.1, total_ms=2.0
    )
    ping_calls = [args for tool, args in lab.calls if tool == "ping"]
    assert [a["host"] for a in ping_calls] == [WEB]  # A와 같이 DNS가 알려 준 주소로 잰다


def test_measure_normal_leaves_missing_values_empty():
    lab = FakeLab(dig__dns=dig_timeout("dns"), ping=ping(sent=5, received=0))
    tools = Toolbox(lab, LAB, Limits(), frozenset({"dig", "curl", "ping"}))
    reading = measure_normal(tools, TARGET)
    assert reading.dns_ms is None
    assert reading.ping_ms is None
    assert reading.alt_dns_ms == 0


# --- 심판


class EventLab(MockLab):
    """실험망 단계와 검사 실행을 한 목록에 순서대로 적는다."""

    def __init__(self, events: list[str]):
        super().__init__()
        self.events = events

    def inject(self, fault):
        self.events.append(f"inject:{fault.id}")
        return super().inject(fault)


class EventRunner(FakeLab):
    def __init__(self, events: list[str]):
        super().__init__(TARGET)
        self.events = events

    def run_probe(self, tool, args):
        self.events.append(f"probe:{tool}")
        return super().run_probe(tool, args)


class SeeBrief:
    """받은 brief만 기억하고 원인을 내지 않는 진단기."""

    model = "none"
    method = "C"

    def __init__(self):
        self.brief: RoundBrief | None = None

    def diagnose(self, brief: RoundBrief, tools: Toolbox) -> Diagnosis:
        self.brief = brief
        return Diagnosis(brief.round_id, self.model, self.method, [])


SCENARIO = Scenario.from_dict(
    {
        "scenario_id": "hidden",
        "target_url": TARGET,
        "complaint": "사이트가 느려요",
        "faults": [{"id": "N1", "params": {"delay_ms": 200}}],
    }
)


def referee(events, diagnoser, *, measure_normal: bool) -> Referee:
    return Referee(
        EventLab(events),
        diagnoser,
        LabInfo.load(ROOT / "config" / "lab.json"),
        runner=EventRunner(events),
        measure_normal=measure_normal,
    )


def test_referee_measures_normal_before_injection_and_passes_it_in_the_brief():
    events: list[str] = []
    diagnoser = SeeBrief()
    record = referee(events, diagnoser, measure_normal=True).run_round(SCENARIO)
    assert record["status"] == "scored", record["invalid_reason"]
    first_inject = events.index("inject:N1")
    assert {"probe:dig", "probe:curl", "probe:ping"} <= set(events[:first_inject])
    assert isinstance(diagnoser.brief.normal, NormalReading)
    assert diagnoser.brief.normal.ping_ms is not None
    assert record["brief"]["normal"]["ping_ms"] == diagnoser.brief.normal.ping_ms
    # 정상값 측정은 진단기의 검사 기록과 한도에 들어가지 않는다.
    assert record["probes"] == []
    assert record["score"]["tool_calls"] == 0


def test_referee_keeps_the_normal_measurement_in_a_referee_only_record():
    events: list[str] = []
    record = referee(events, SeeBrief(), measure_normal=True).run_round(SCENARIO)
    check = record["normal_check"]
    assert [p["tool"] for p in check["probes"]] == ["dig", "dig", "curl", "ping"]
    assert check["rejected_calls"] == []
    assert check["error"] is None


class PingFails(EventRunner):
    def run_probe(self, tool, args):
        if tool == "ping":
            raise OSError("ping 실행 실패")
        return super().run_probe(tool, args)


def test_referee_records_rejected_normal_probes_and_still_scores():
    events: list[str] = []
    diagnoser = SeeBrief()
    ref = referee(events, diagnoser, measure_normal=True)
    ref.runner = PingFails(events)
    record = ref.run_round(SCENARIO)
    assert record["status"] == "scored", record["invalid_reason"]
    assert diagnoser.brief.normal.ping_ms is None
    rejected = record["normal_check"]["rejected_calls"]
    assert [c["tool"] for c in rejected] == ["ping"]
    assert "OSError" in rejected[0]["reason"]


def test_referee_records_why_the_normal_measurement_failed(monkeypatch):
    def broken(tools, url):
        raise RuntimeError("측정 중 오류")

    monkeypatch.setattr(normal_reading, "measure_normal", broken)
    events: list[str] = []
    diagnoser = SeeBrief()
    record = referee(events, diagnoser, measure_normal=True).run_round(SCENARIO)
    assert record["status"] == "scored", record["invalid_reason"]
    assert diagnoser.brief.normal is None
    assert record["normal_check"]["error"] == "RuntimeError: 측정 중 오류"


def test_referee_skips_normal_measurement_unless_enabled():
    events: list[str] = []
    diagnoser = SeeBrief()
    record = referee(events, diagnoser, measure_normal=False).run_round(SCENARIO)
    assert record["status"] == "scored", record["invalid_reason"]
    assert diagnoser.brief.normal is None
    assert not [e for e in events if e.startswith("probe:")]
    assert record["normal_check"] is None


def test_round_record_always_has_llm_turns():
    record = referee([], SeeBrief(), measure_normal=False).run_round(SCENARIO)
    assert record["llm_turns"] == []


# --- 방식 A: 정상값 대비 증가로 판정


def run_rules(lab: FakeLab, normal: NormalReading | None):
    brief = RoundBrief("r1", lab.url, "사이트가 느려요", Limits(), normal)
    tools = Toolbox(lab, LAB, brief.limits, frozenset(TOOLS))
    return [f.label for f in RuleDiagnoser().diagnose(brief, tools).findings]


SLOWISH = dict(
    ping=ping(rtts=(64.0, 65.0, 66.0)),
    ping__big=ping(sent=3, size=1472, rtts=(64.5, 65.2, 66.1)),
)


def test_rules_judge_path_delay_against_the_normal_rtt():
    # 평소에도 60ms 걸리는 경로라면 65ms는 지연이 아니다.
    assert run_rules(FakeLab(**SLOWISH), NormalReading(ping_ms=60.0)) == []


def test_rules_without_a_normal_reading_keep_the_absolute_threshold():
    assert run_rules(FakeLab(**SLOWISH), None) == [FAULTS["N1"].label]


def test_rules_still_see_delay_far_above_the_normal_rtt():
    assert run_rules(FakeLab(**SLOWISH), NormalReading(ping_ms=0.4)) == [FAULTS["N1"].label]


def test_rules_judge_slow_lookup_against_the_normal_lookup():
    lab = dict(dig__dns=dig_timeout("dns"), curl=curl(lookup=0.15, connect=0.1502))
    assert run_rules(FakeLab(**lab), None) == [FAULTS["D4"].label]
    assert run_rules(FakeLab(**lab), NormalReading(lookup_ms=120.0)) == []
