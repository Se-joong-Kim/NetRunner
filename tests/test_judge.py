import json
from pathlib import Path

import pytest

from netrunner.breaker import BreakerError, FixedBreaker
from netrunner.contracts import (
    ContractError,
    Diagnosis,
    Limits,
    NormalReading,
    Scenario,
    read_json,
)
from netrunner.diagnoser import ReplayDiagnoser
from netrunner.faults import FAULTS
from netrunner.lab import MockLab, ReplayRunner
from netrunner.referee import Referee, feedback_for
from netrunner.report import render_html, summarize
from netrunner.scoring import score
from netrunner.tools import check_args
from netrunner.validate import LabInfo, find_clues, validate

ROOT = Path(__file__).resolve().parent.parent
FI = ROOT / "fixtures" / "first_integration"
EX = ROOT / "fixtures" / "scoring_examples"
LAB = LabInfo.load(ROOT / "config" / "lab.json")
LAB.enabled_faults = list(FAULTS)  # 심판 규칙은 아직 실험망에 구현되지 않은 장애도 검사한다.

# 자주 쓰는 고정 입력. 테스트에서 바꿀 때는 dict(R2_DIAG, **patch)처럼 복사한다.
R1_SC, R1_DIAG = (
    read_json(FI / "r1_dns_old_ip.scenario.json"),
    read_json(FI / "r1_dns_old_ip.diagnosis.json"),
)
R2_SC, R2_DIAG = (
    read_json(FI / "r2_tcp_refused.scenario.json"),
    read_json(FI / "r2_tcp_refused.diagnosis.json"),
)
X1_SC = read_json(EX / "x1_wrong_cause_and_fake_evidence.scenario.json")
X1_DIAG = read_json(EX / "x1_wrong_cause_and_fake_evidence.diagnosis.json")
X2_SC, X2_DIAG = (
    read_json(EX / "x2_masked_second_fault.scenario.json"),
    read_json(EX / "x2_masked_second_fault.diagnosis.json"),
)
X3_SC = read_json(EX / "x3_rejected_proposal.scenario.json")


def scenario(**kw) -> Scenario:
    d = {
        "scenario_id": "T",
        "target_url": "http://shop.lab/",
        "complaint": "사이트가 열리지 않아요.",
        "faults": [{"id": "T2", "params": {"port": 80}}],
    }
    d.update(kw)
    return Scenario.from_dict(d)


def diagnosis(findings, trace=None) -> Diagnosis:
    return Diagnosis.from_dict(
        {"round_id": "r", "model": "m", "method": "C", "findings": findings, "trace": trace or []}
    )


def score_of(sc: dict, diag: dict, observable=(True,), **kw):
    return score(
        Scenario.from_dict(sc),
        list(observable),
        Diagnosis.from_dict(diag),
        kw.pop("elapsed_s", 1.0),
        probes=Diagnosis.from_dict(diag).trace,
        **kw,
    )


# ---------------------------------------------------------------- 검증


def test_fixture_scenarios_pass_validation():
    for sc in (R1_SC, R2_SC):
        assert validate(Scenario.from_dict(sc), LAB).ok


def test_rejected_proposal_reports_range_and_clue():
    v = validate(Scenario.from_dict(X3_SC), LAB)
    assert not v.ok
    assert any("loss_pct" in e for e in v.errors)
    assert any("단서" in e for e in v.errors)


@pytest.mark.parametrize(
    "text",
    [
        "IP가 이상해요",
        "인증서 경고가 떠요",
        "mtu 문제 같아요",
        "포트가 막힌 듯",
        "it redirects forever",
        "certificates warning",
        "couldn't resolve it",
        "resolving takes ages",
        "some ports closed",
        "packets vanish",
    ],
)
def test_clue_words_detected_with_particles_and_inflections(text):
    assert find_clues(text)


@pytest.mark.parametrize(
    "text",
    ["사이트가 열리지 않아요.", "한참 있다가 열리기 시작해요", "ZIP 파일 다운로드가 멈춰요"],
)
def test_plain_complaints_have_no_clues(text):
    assert not find_clues(text)


@pytest.mark.parametrize(
    "faults, needle",
    [
        ([{"id": "T2", "params": {"port": 443}}], "포트"),
        ([{"id": "D1", "params": {"domain": "news.lab"}}], "도메인"),
        ([{"id": "D2", "params": {"domain": "shop.lab", "ip": "10.20.0.10"}}], "정상 서버"),
        ([{"id": "D2", "params": {"domain": "shop.lab", "ip": "8.8.8.8"}}], "대역"),
        ([{"id": "T1", "params": {"port": 80}}, {"id": "T2", "params": {"port": 80}}], "함께"),
        ([{"id": "X9"}], "허용 목록"),
        ([{"id": "N1", "params": {"delay_ms": 100, "bogus": 1}}], "정의되지"),
        ([{"id": "N1", "params": {}}], "필수"),
        ([], "1~3"),
    ],
)
def test_validation_rules(faults, needle):
    v = validate(scenario(faults=faults), LAB)
    assert not v.ok and any(needle in e for e in v.errors), v.errors


def test_fault_not_yet_enabled_in_lab_is_rejected():
    lab = LabInfo(LAB.domains, LAB.web_ip, LAB.subnet, enabled_faults=["D2", "T2"])
    v = validate(scenario(faults=[{"id": "S1"}]), lab)
    assert any("구현되지" in e for e in v.errors)


def test_malformed_target_url_is_rejected_not_crash():
    v = validate(scenario(target_url="http://shop.lab:99999/"), LAB)
    assert not v.ok and "형식 오류" in v.errors[0]
    v = validate(scenario(target_url="http://[::1/"), LAB)
    assert not v.ok and "형식 오류" in v.errors[0]
    assert not validate(scenario(target_url="ftp://shop.lab/"), LAB).ok
    assert not validate(scenario(target_url="http://shop.lab:0/"), LAB).ok


@pytest.mark.parametrize(
    "kw",
    [
        {"faults": [{"id": "D2", "params": {"domain": "shop.lab\ud800", "ip": "10.20.0.99"}}]},
        {"faults": [{"id": "D2", "params": {"domain": "shop.lab", "ip": "10.20.0.\ud800"}}]},
        {"faults": [{"id": "X\ud800", "params": {}}]},
        {"faults": [{"id": "T2", "params": {"port": 80, "p\ud800": 1}}]},
        {"target_url": "http://shop.lab:\ud800/"},
    ],
)
def test_validate_errors_escape_model_values(kw):
    # 짝 없는 서로게이트가 오류 문구에 그대로 들어가면 기록을 UTF-8로 쓸 때 깨진다(#29).
    v = validate(scenario(**kw), LAB)
    assert v.errors
    for e in v.errors:
        e.encode("utf-8")
    assert any("\\ud800" in e for e in v.errors)


def test_integer_ip_param_is_rejected():
    spec = {"id": "D2", "params": {"domain": "shop.lab", "ip": 167772170}}
    v = validate(scenario(faults=[spec]), LAB)
    assert any("IP 형식이 아님" in e for e in v.errors)


def test_b2_block_ip_must_be_the_lab_block_page():
    block = LAB.hosts["block_page"]
    other = "10.20.0.99"
    assert other != block
    bad = {"id": "B2", "params": {"domain": "shop.lab", "block_ip": other}}
    v = validate(scenario(faults=[bad]), LAB)
    assert any("실험망이 받는 주소" in e for e in v.errors)
    good = {"id": "B2", "params": {"domain": "shop.lab", "block_ip": block}}
    v = validate(scenario(faults=[good]), LAB)
    assert not any("실험망이 받는 주소" in e for e in v.errors)


def test_tls_and_sni_faults_require_https():
    v = validate(scenario(target_url="http://shop.lab/", faults=[{"id": "S1"}]), LAB)
    assert any("https" in e for e in v.errors)
    v = validate(scenario(target_url="https://shop.lab/", faults=[{"id": "S1"}]), LAB)
    assert v.ok


def test_masked_fault_named_in_finding_is_false_positive():
    # D3가 T1을 가린다. T1을 짚은 진단은 짝이 없어 오탐이어야 한다.
    sc = {
        "scenario_id": "T",
        "target_url": "http://shop.lab/",
        "complaint": "사이트가 열리지 않아요.",
        "faults": [{"id": "D3", "params": {"domain": "shop.lab"}}, {"id": "T1"}],
    }
    s = score_of(
        sc,
        {
            "round_id": "r",
            "model": "m",
            "method": "C",
            "findings": [{"stage": "TCP", "cause": "무응답 차단"}],
        },
        observable=(True, False),
    )
    assert s.faults[1].verdict == "masked"
    assert s.false_positives == ["TCP / 무응답 차단"]


def test_dns_wrong_ip_masks_later_tcp_fault_but_not_path_fault():
    v = validate(
        scenario(
            faults=[
                {"id": "D2", "params": {"domain": "shop.lab", "ip": "10.20.0.99"}},
                {"id": "T2", "params": {"port": 80}},
                {"id": "N1", "params": {"delay_ms": 200}},
            ]
        ),
        LAB,
    )
    assert v.ok
    assert v.observable == [True, False, True]


@pytest.mark.parametrize(
    "faults",
    [
        [
            {"id": "N1", "params": {"delay_ms": 80}},
            {"id": "N2", "params": {"loss_pct": 10}},
        ],
        [
            {"id": "D1", "params": {"domain": "shop.lab"}},
            {"id": "D4", "params": {"delay_ms": 500}},
        ],
        [
            {"id": "N3", "params": {"min_size": 1300}},
            {"id": "T2", "params": {"port": 80}},
        ],
    ],
)
def test_lab_unsupported_combinations_are_rejected_by_shared_validation(faults):
    v = validate(scenario(faults=faults), LAB)
    assert not v.ok
    assert any("faults:" in error for error in v.errors)


@pytest.mark.parametrize("fault_id", ["B1", "B2"])
def test_blocking_fault_with_n1_is_observable(fault_id):
    params = {"domain": "shop.lab"}
    if fault_id == "B2":
        params["block_ip"] = LAB.hosts["block_page"]
    v = validate(
        scenario(
            target_url="https://shop.lab/",
            faults=[{"id": fault_id, "params": params}, {"id": "N1", "params": {"delay_ms": 200}}],
        ),
        LAB,
    )
    assert v.ok, v.errors
    assert v.observable == [True, True]


@pytest.mark.parametrize(
    "faults,observable",
    [
        (
            [
                {"id": "B1", "params": {"domain": "shop.lab"}},
                {"id": "T2", "params": {"port": 443}},
            ],
            [False, True],
        ),
        (
            [
                {"id": "B1", "params": {"domain": "shop.lab"}},
                {"id": "D1", "params": {"domain": "shop.lab"}},
            ],
            [False, True],
        ),
        (
            [{"id": "B1", "params": {"domain": "shop.lab"}}, {"id": "S1"}],
            [True, False],
        ),
        (
            [{"id": "B1", "params": {"domain": "shop.lab"}}, {"id": "H1"}],
            [True, False],
        ),
        (
            [
                {
                    "id": "B2",
                    "params": {"domain": "shop.lab", "block_ip": LAB.hosts["block_page"]},
                },
                {"id": "D4", "params": {"delay_ms": 3000}},
            ],
            [True, True],
        ),
        (
            [
                {
                    "id": "B2",
                    "params": {"domain": "shop.lab", "block_ip": LAB.hosts["block_page"]},
                },
                {"id": "N1", "params": {"delay_ms": 2000, "jitter_ms": 500}},
                {"id": "H1"},
            ],
            [True, True, False],
        ),
        (
            [
                {"id": "B1", "params": {"domain": "shop.lab"}},
                {"id": "H1"},
                {"id": "N2", "params": {"loss_pct": 30}},
            ],
            [True, False, True],
        ),
        (
            [
                {"id": "B1", "params": {"domain": "shop.lab"}},
                {
                    "id": "B2",
                    "params": {"domain": "shop.lab", "block_ip": LAB.hosts["block_page"]},
                },
            ],
            [False, True],
        ),
    ],
)
def test_blocking_fault_composites_validate_with_layer_observability(faults, observable):
    v = validate(scenario(target_url="https://shop.lab/", faults=faults), LAB)
    assert v.ok, v.errors
    assert v.observable == observable


def test_tls_fault_masks_http_fault_regardless_of_scenario_order():
    v = validate(
        scenario(
            target_url="https://shop.lab/",
            faults=[{"id": "H1"}, {"id": "S1"}],
        ),
        LAB,
    )
    assert v.ok
    assert v.observable == [False, True]


def test_sni_block_masks_certificate_fault():
    v = validate(
        scenario(
            target_url="https://shop.lab/",
            faults=[{"id": "B1", "params": {"domain": "shop.lab"}}, {"id": "S1"}],
        ),
        LAB,
    )
    assert v.observable == [True, False]


# ---------------------------------------------------------------- 채점


def test_first_integration_round1_scores_correct():
    s = score_of(R1_SC, R1_DIAG)
    assert [f.verdict for f in s.faults] == ["correct"]
    assert s.cause_correct == 1 and not s.false_positives
    # 예전 IP가 보이는 dig 출력은 자동으로 지지, 다른 DNS·직접 요청은 사람이 확인
    assert [c.supported for c in s.evidence] == [True, None, None]
    assert [c.probe_id for c in s.evidence] == ["p2", "p3", "p4"]


def test_wrong_cause_fake_packet_and_unsupported_false_positive():
    s = score_of(X1_SC, X1_DIAG)
    assert s.faults[0].verdict == "cause_wrong"
    assert (s.stage_correct, s.cause_correct) == (1, 0)
    assert s.false_positives == ["DNS / 지연"]
    by_ref = {c.ref: c for c in s.evidence}
    assert not by_ref["pcap:p3#40"].exists  # 캡처에는 패킷이 2개뿐
    # "Connection refused"는 무응답 차단(DROP)이라는 주장을 지지하지 않는다
    assert by_ref["probe:p1"].supported is not True
    assert by_ref[""].reason == "근거 없음"
    assert s.evidence_valid == 0


def test_stage_aliases_and_wrong_stage():
    sc = scenario(faults=[{"id": "N2", "params": {"loss_pct": 10}}])
    ok = score(sc, [True], diagnosis([{"stage": "path", "cause": "packet loss"}]), 1.0, probes=[])
    assert ok.faults[0].verdict == "correct"
    wrong = score(sc, [True], diagnosis([{"stage": "TCP", "cause": "연결 거부"}]), 1.0, probes=[])
    assert wrong.faults[0].verdict == "stage_wrong" and wrong.faults[0].finding == 0
    assert wrong.false_positives == ["TCP / 연결 거부"]
    nothing = score(sc, [True], diagnosis([]), 1.0, probes=[])
    assert nothing.faults[0].verdict == "missed" and nothing.scored_faults == 1


def test_one_wrong_stage_finding_marks_only_one_fault_stage_wrong():
    sc = scenario(
        faults=[
            {"id": "D4", "params": {"delay_ms": 800}},
            {"id": "N1", "params": {"delay_ms": 200}},
        ]
    )
    s = score(
        sc, [True, True], diagnosis([{"stage": "TCP", "cause": "연결 거부"}]), 1.0, probes=[]
    )
    assert sorted(f.verdict for f in s.faults) == ["missed", "stage_wrong"]


def test_masked_fault_is_excluded_and_not_counted_as_false_positive():
    s = score_of(X2_SC, X2_DIAG, observable=(True, False))
    assert [f.verdict for f in s.faults] == ["correct", "masked"]
    assert s.scored_faults == 1 and s.cause_correct == 1 and not s.false_positives


def test_time_limit_uses_judge_measurement_not_self_report():
    s = score_of(R2_SC, dict(R2_DIAG, elapsed_s=0), elapsed_s=900, limits=Limits(max_seconds=300))
    assert any("900s" in v for v in s.limit_violations) and s.elapsed_s == 900


@pytest.mark.parametrize(
    "patch",
    [
        {"trace": [{"probe_id": "p1", "tool": "tcpdump", "output": "x", "packets": "12"}]},
        {"findings": [{"stage": None, "cause": "x"}]},
        {"findings": [{"stage": "TCP", "cause": "x", "evidence": [{"ref": 3}]}]},
    ],
)
def test_malformed_diagnosis_is_contract_error(patch):
    with pytest.raises(ContractError):
        Diagnosis.from_dict(dict(R2_DIAG, **patch))
    rec, _ = run_one(diag=ReplayDiagnoser([dict(R2_DIAG, **patch)]))
    assert rec["status"] == "invalid" and "형식 오류" in rec["invalid_reason"]


# ---------------------------------------------------------------- 심판 라운드


class Boom:
    model, method = "glm-5.3-flash", "C"

    def diagnose(self, brief, tools):
        raise TimeoutError("GLM 응답 없음")


def run_one(lab=None, diag=None, sc=None, runner=None):
    lab = lab or MockLab()
    diag = diag if diag is not None else ReplayDiagnoser([R2_DIAG])
    runner = runner or ReplayRunner.from_diagnoses([R2_DIAG])
    referee = Referee(lab, diag, LAB, runner=runner)
    return referee.run_round(Scenario.from_dict(sc or R2_SC)), lab


def test_round_hides_answer_from_diagnoser():
    seen = []

    class Spy:
        model, method = "fixture", "C"

        def diagnose(self, brief, tools):
            seen.append(brief)
            return ReplayDiagnoser([R2_DIAG]).diagnose(brief, tools)

    rec, lab = run_one(diag=Spy())
    assert rec["status"] == "scored" and rec["reset_verified"]
    assert set(vars(seen[0])) == {"round_id", "target_url", "complaint", "limits", "normal"}
    # 정상값(#119)은 주입 전에 잰 숫자만 담는다. 이 진입점은 재지 않는다.
    assert seen[0].normal is None
    assert set(NormalReading.__dataclass_fields__) == {
        "ping_ms",
        "dns_ms",
        "alt_dns_ms",
        "lookup_ms",
        "connect_ms",
        "total_ms",
    }
    assert lab.calls[-2:] == ["reset", "health_check"]


def test_combo_round_uses_shared_injection_order_and_symptom_verification():
    sc = {
        "scenario_id": "combo",
        "target_url": "http://shop.lab/",
        "complaint": "사이트가 열리지 않아요.",
        "faults": [
            {"id": "T1", "params": {"port": 80}},
            {"id": "D1", "params": {"domain": "shop.lab"}},
        ],
    }
    rec, lab = run_one(sc=sc)
    assert rec["status"] == "scored"
    assert lab.calls[:3] == ["health_check", "inject:D1", "inject:T1"]
    assert lab.calls[3] == "verify_symptom"
    assert rec["validation"]["observable"] == [False, True]
    assert rec["score"]["faults"][0]["verdict"] == "masked"


def test_match_scores_supported_multi_fault_scenario():
    combo = scenario(
        faults=[
            {"id": "D1", "params": {"domain": "shop.lab"}},
            {"id": "N1", "params": {"delay_ms": 80}},
        ]
    )
    records = Referee(
        MockLab(),
        ReplayDiagnoser([R2_DIAG]),
        LAB,
        runner=ReplayRunner.from_diagnoses([R2_DIAG]),
    ).run_match(FixedBreaker([combo]), rounds=1)
    assert [record["status"] for record in records] == ["scored"]
    assert records[0]["validation"]["observable"] == [True, True]


@pytest.mark.parametrize(
    "lab, reason",
    [
        (MockLab(fail_inject={"T2"}), "주입 실패"),
        (MockLab(no_symptom=True), "증상 재현 실패"),
    ],
)
def test_invalid_rounds_still_reset_lab(lab, reason):
    rec, lab = run_one(lab=lab)
    assert rec["status"] == "invalid" and reason in rec["invalid_reason"]
    assert "reset" in lab.calls and not lab.active


@pytest.mark.parametrize("where", ["inject", "verify_symptom", "health_check"])
def test_lab_exceptions_become_invalid_rounds(where):
    def boom(*a):
        raise RuntimeError("docker exec failed")

    lab = MockLab()
    setattr(lab, where, boom)
    rec, _ = run_one(lab=lab)
    assert rec["status"] == "invalid" and rec["finished_at"]
    assert any("RuntimeError" in s["detail"] for s in rec["lab_log"])


def test_diagnoser_crash_is_invalid_round_and_lab_is_reset():
    rec, _ = run_one(diag=Boom())
    assert rec["status"] == "invalid" and "TimeoutError" in rec["invalid_reason"]
    assert rec["reset_verified"]


def test_rejected_proposal_never_touches_lab():
    rec, lab = run_one(sc=X3_SC)
    assert rec["status"] == "rejected" and lab.calls == []
    assert rec["reset_verified"] is None and rec["finished_at"]


def test_match_retries_rejected_proposals_and_stops_on_dirty_lab():
    good = Scenario.from_dict(X1_SC)
    x1_runner = ReplayRunner.from_diagnoses([X1_DIAG])
    recs = Referee(MockLab(), ReplayDiagnoser([X1_DIAG]), LAB, runner=x1_runner).run_match(
        FixedBreaker([Scenario.from_dict(X3_SC), good]), rounds=1
    )
    assert [r["status"] for r in recs] == ["rejected", "scored"]

    dirty = Referee(MockLab(broken_reset=True), ReplayDiagnoser([]), LAB)
    recs = dirty.run_match(FixedBreaker([good, good]), rounds=2)
    assert len(recs) == 1 and recs[0]["reset_verified"] is False


@pytest.mark.parametrize("completed", [0, 1])
def test_match_logs_breaker_failure_and_preserves_completed_rounds(tmp_path, completed):
    lab = MockLab()
    path = tmp_path / "rounds.jsonl"
    proposals = iter([Scenario.from_dict(R2_SC)] * completed)
    calls_at_failure = []

    class FailingBreaker:
        def propose(self, history):
            assert len(history) == len(calls_at_failure)
            calls_at_failure.append(list(lab.calls))
            proposal = next(proposals, None)
            if proposal is None:
                raise BreakerError("adapter-private-detail")
            return proposal

    referee = Referee(
        lab,
        ReplayDiagnoser([R2_DIAG] * completed),
        LAB,
        records_path=path,
        runner=ReplayRunner.from_diagnoses([R2_DIAG] * completed),
    )
    records = referee.run_match(FailingBreaker(), rounds=3)

    assert [r["status"] for r in records] == ["scored"] * completed + ["proposal_failed"]
    assert len(calls_at_failure) == completed + 1 and lab.calls == calls_at_failure[-1]
    failure = records[-1]
    assert failure["scenario_id"] is None and failure["answer"] is None
    assert failure["reset_verified"] is None and failure["score"] is None
    assert failure["lab_log"] == [] and feedback_for(failure) is None
    assert failure["model"] is None and failure["method"] is None
    assert failure["started_at"] <= failure["finished_at"]
    saved = path.read_text(encoding="utf-8")
    assert [json.loads(line) for line in saved.splitlines()] == records
    assert "adapter-private-detail" not in saved
    rows = summarize(records)
    assert [r["rounds"] for r in rows] == ["1/1 (100%)"] * completed
    assert [r["repro"] for r in rows] == ["1/1 (100%)"] * completed
    page = render_html(records)
    assert f"라운드 {completed}개" in page and "Breaker 제안 실패 1개" in page


def test_breaker_cannot_label_its_rounds_as_fixed_set():
    sc = Scenario.from_dict(dict(X1_SC, origin="fixed"))
    x1_runner = ReplayRunner.from_diagnoses([X1_DIAG])
    recs = Referee(MockLab(), ReplayDiagnoser([X1_DIAG]), LAB, runner=x1_runner).run_match(
        FixedBreaker([sc]), rounds=1
    )
    assert recs[0]["origin"] == "breaker" and feedback_for(recs[0]) is not None


def test_feedback_only_for_breaker_rounds():
    rec, _ = run_one()
    assert feedback_for(rec) is None  # 고정 세트는 Breaker 입력에서 제외
    rec, _ = run_one(
        diag=ReplayDiagnoser([X1_DIAG]), sc=X1_SC, runner=ReplayRunner.from_diagnoses([X1_DIAG])
    )
    fb = feedback_for(rec)
    assert (
        fb.valid
        and fb.outcomes[0].verdict == "cause_wrong"
        and fb.false_positives == ["DNS / 지연"]
    )
    rec, _ = run_one(sc=X3_SC)
    fb = feedback_for(rec)
    assert not fb.valid and "loss_pct" in fb.invalid_reason


def test_breaker_feedback_drops_diagnoser_error_text():
    class Broken:
        model, method = "fixture", "C"

        def diagnose(self, brief, tools):
            raise RuntimeError("opencode 종료 코드 1: 비밀 stderr")

    rec, _ = run_one(diag=Broken(), sc=dict(R2_SC, origin="breaker"))
    assert "비밀 stderr" in rec["invalid_reason"]  # 심판 기록에는 원문이 남는다
    fb = feedback_for(rec)
    assert not fb.valid and fb.invalid_reason == "진단 실행 오류"


def test_records_are_appended_as_jsonl(tmp_path):
    out = tmp_path / "rounds.jsonl"
    Referee(MockLab(), ReplayDiagnoser([R2_DIAG]), LAB, records_path=out).run_round(
        Scenario.from_dict(R2_SC)
    )
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["score"]["cause_correct"] == 1


# ---------------------------------------------------------------- 결과


def test_summary_and_html():
    recs = [run_one()[0], run_one(lab=MockLab(no_symptom=True))[0], run_one(sc=X3_SC)[0]]
    rows = summarize(recs)
    assert len(rows) == 1  # 거부된 제안은 모델 행에 들어가지 않는다
    assert rows[0]["rounds"] == "1/2 (50%)" and rows[0]["cause_acc"] == "1/1 (100%)"
    page = render_html(recs, rows)
    assert (
        "Connection refused" in page and "증상 재현 실패" in page and "실험망 사용 안 함" in page
    )


def test_summary_counts_symptom_reproduction():
    # 주입 실패와 증상 미재현은 재현 실패로, 거부된 제안은 시도에서 뺀다.
    recs = [
        run_one()[0],
        run_one(lab=MockLab(no_symptom=True))[0],
        run_one(lab=MockLab(fail_inject={"T2"}))[0],
        run_one(sc=X3_SC)[0],
    ]
    assert summarize(recs)[0]["repro"] == "1/3 (33%)"


def test_cited_probe_output_embedded_once():
    page = render_html(
        [
            run_one(
                diag=ReplayDiagnoser(
                    [
                        dict(
                            R2_DIAG,
                            findings=[
                                {
                                    "stage": "TCP",
                                    "cause": "연결 거부",
                                    "evidence": ["probe:p1", "probe:p1", "pcap:p3#1", "pcap:p3#2"],
                                }
                            ],
                        )
                    ]
                )
            )[0]
        ]
    )
    assert page.count("after 2 ms: Connection refused") == 1


def test_diagnoser_failures_count_against_that_model():
    good = ReplayDiagnoser([dict(R2_DIAG, model="glm-5.3-flash")])
    rows = summarize([run_one(diag=good)[0], run_one(diag=Boom())[0]])
    assert len(rows) == 1 and rows[0]["rounds"] == "1/2 (50%)"


def test_diagnoser_failure_counts_as_missed_in_accuracy():
    # 설계안 9.3: 정확도는 심은 장애마다 센다. 증상이 재현된 뒤 진단기가
    # 실패한 라운드는 그 장애를 못 맞힌 것으로 분모에 넣는다.
    good = ReplayDiagnoser([dict(R2_DIAG, model="glm-5.3-flash")])
    recs = [run_one(diag=good)[0], run_one(diag=Boom())[0]]
    (row,) = summarize(recs)
    assert row["stage_acc"] == "1/2 (50%)" and row["cause_acc"] == "1/2 (50%)"
    assert row["diag_failed"] == 1
    assert row["fooled"] == "1/2 (50%)"


def test_lab_side_invalid_round_stays_out_of_accuracy():
    # 증상이 재현되지 않은 라운드는 진단기 책임이 아니므로 분모에서 뺀다.
    recs = [run_one()[0], run_one(lab=MockLab(no_symptom=True))[0]]
    (row,) = summarize(recs)
    assert row["cause_acc"] == "1/1 (100%)" and row["diag_failed"] == 0


# ------------------------------------------------- 근거 자동 판정(신호)


@pytest.mark.parametrize(
    "fault_id, params, output, expected",
    [
        # 주입 지연 이상의 ping 값은 자동 지지, 정상 ping은 지지 안 함
        ("N1", {"delay_ms": 20}, "64 bytes: icmp_seq=1 time=25.3 ms", True),
        ("N1", {"delay_ms": 200}, "64 bytes: icmp_seq=1 time=412 ms", True),
        ("N1", {"delay_ms": 200}, "64 bytes: icmp_seq=1 time=0.42 ms", False),
        # 0이 아닌 손실률만 지지
        ("N2", {"loss_pct": 10}, "10% packet loss", True),
        ("N2", {"loss_pct": 1}, "0% packet loss", False),
        # 만료 판정: -checkend 출력은 "will not expire"와 구분된다
        ("S1", {}, "Certificate will expire", True),
        ("S1", {}, "Certificate will not expire", False),
        ("S1", {}, "SSL certificate problem: certificate has expired", True),
    ],
)
def test_signal_auto_judgement(fault_id, params, output, expected):
    from netrunner.faults import FAULTS
    from netrunner.scoring import _signal_hit, _signal_patterns

    patterns = _signal_patterns(FAULTS[fault_id], params)
    assert any(_signal_hit(p, floor, output) for p, floor in patterns) is expected


# ------------------------------------------------- 도구 창구 기록으로 채점


class ToolUser:
    """창구로 검사를 부르는 시험용 진단기. hook(brief, tools)가 동작을 정한다."""

    model = "fixture"

    def __init__(self, hook, method="C"):
        self.hook, self.method, self.tools = hook, method, None

    def diagnose(self, brief, tools):
        self.tools = tools
        return self.hook(brief, tools)


def finding(ref):
    return {"stage": "TCP", "cause": "연결 거부", "evidence": [{"ref": ref}]}


def test_self_reported_trace_is_not_evidence():
    fake = {"probe_id": "p1", "tool": "curl", "args": {}, "output": "Connection refused"}

    def hook(brief, tools):
        return Diagnosis.from_dict(
            {
                "round_id": brief.round_id,
                "model": "fixture",
                "method": "C",
                "findings": [finding("probe:p1")],
                "trace": [fake],
            }
        )

    rec, _ = run_one(diag=ToolUser(hook))
    assert rec["score"]["evidence"][0]["exists"] is False


def test_probes_recorded_from_toolbox():
    rec, _ = run_one()
    assert [p["probe_id"] for p in rec["probes"]] == ["p1", "p2", "p3"]
    assert rec["score"]["cause_correct"] == 1


def test_unknown_method_is_invalid():
    rec, _ = run_one(diag=ToolUser(lambda b, t: None, method="Z"))
    assert rec["status"] == "invalid" and "진단 방식" in rec["invalid_reason"]
    assert rec["reset_verified"] is True


def test_method_b_gets_no_tools():
    diag = ToolUser(lambda b, t: diagnosis([]), method="B")
    run_one(diag=diag)
    assert diag.tools.specs() == []


def test_probes_kept_when_diagnoser_raises():
    def hook(brief, tools):
        tools.call("dig", {"domain": "shop.lab"})
        raise TimeoutError("GLM 응답 없음")

    rec, _ = run_one(diag=ToolUser(hook))
    assert len(rec["probes"]) == 1
    assert rec["status"] == "invalid" and rec["reset_verified"] is True


def test_toolbox_closed_after_round():
    diag = ToolUser(lambda b, t: diagnosis([]))
    run_one(diag=diag)
    assert diag.tools.call("dig", {"domain": "shop.lab"}).probe_id is None


def test_report_falls_back_to_old_trace():
    rec, _ = run_one()
    old = dict(rec, diagnosis=dict(rec["diagnosis"], trace=rec["probes"]))
    del old["probes"]
    assert "after 2 ms: Connection refused" in render_html([old])


@pytest.mark.parametrize(
    "url",
    [
        "http://shop.lab/",
        "https://news.lab:8443/a?b=1",
        "http://shop.lab/" + "a" * 250,
        "http://u:p@shop.lab/",
        "http://shop.lab/a b",
        "http://shop.lab/[1-9]",
        "http://example.com/",
    ],
)
def test_scenario_url_and_probe_url_follow_one_rule(url):
    # Breaker가 통과시킨 대상 URL은 Diagnoser가 검사할 수 있어야 한다.
    # H1은 URL에 걸린 매개변수가 없어 URL 규칙만 비교할 수 있다.
    ok_for_scenario = validate(scenario(target_url=url, faults=[{"id": "H1"}]), LAB).ok
    ok_for_probe = check_args("curl", {"url": url}, LAB) is None
    assert ok_for_scenario == ok_for_probe


def test_bad_rejected_args_do_not_break_records(tmp_path):
    out = tmp_path / "rounds.jsonl"

    def hook(brief, tools):
        tools.call("dig", {(1, 2): "x"})
        return Diagnosis(brief.round_id, "fixture", "C", [])

    referee = Referee(MockLab(), ToolUser(hook), LAB, records_path=out, runner=ReplayRunner([]))
    rec = referee.run_round(Scenario.from_dict(R2_SC))
    assert rec["status"] == "scored"
    assert len(out.read_text(encoding="utf-8").splitlines()) == 1


def test_round_records_probe_runner():
    rec, _ = run_one()
    assert rec["probe_runner"] == "ReplayRunner"
    bare = Referee(MockLab(), ReplayDiagnoser([R2_DIAG]), LAB).run_round(Scenario.from_dict(R2_SC))
    assert bare["probe_runner"] is None
