import json
import os
import subprocess
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from netrunner.__main__ import cmd_lab_check
from netrunner.contracts import FaultSpec, LabResult, Scenario, read_json
from netrunner.diagnoser import ReplayDiagnoser
from netrunner.docker_lab import ROOT, DockerLab
from netrunner.faults import FAULTS
from netrunner.lab import order_faults_for_injection
from netrunner.referee import Referee
from netrunner.tools import missing_parts
from netrunner.validate import LabInfo, validate


def test_lab_scripts_keep_lf_line_endings():
    # Windows(core.autocrlf=true)에서 CRLF로 풀리면 컨테이너의 sh가
    # "set: illegal option -"로 바로 종료된다.
    scripts = [*(ROOT / "lab").glob("*.sh"), ROOT / "lab" / "Dockerfile"]
    assert [p.name for p in scripts if b"\r" in p.read_bytes()] == []


def test_config_enables_all_sixteen_faults():
    assert set(DockerLab().lab_info.enabled_faults) == set(FAULTS)


def test_invalid_faults_and_urls_never_run_commands(monkeypatch):
    lab = DockerLab()
    monkeypatch.setattr(lab, "_run", lambda *args, **kwargs: pytest.fail("unexpected command"))
    assert not lab.inject(FaultSpec("D2", {"domain": "shop.lab", "ip": "8.8.8.8"})).ok
    assert not lab.inject(FaultSpec("D2", {"domain": "shop.lab", "ip": "10.20.0.10"})).ok
    assert not lab.inject(FaultSpec("T1", {"port": True})).ok
    assert not lab.inject(FaultSpec("N1", {"delay_ms": 19})).ok
    assert not lab.inject(FaultSpec("N1", {"delay_ms": True})).ok
    assert not lab.inject(FaultSpec("D4", {"delay_ms": 99})).ok
    assert not lab.inject(FaultSpec("N4", {"rate_kbit": 10000.5})).ok
    assert not lab.inject(FaultSpec("B1", {"domain": "example.com"})).ok
    assert not lab.inject(FaultSpec("B2", {"domain": "shop.lab", "block_ip": "10.20.0.99"})).ok
    assert not lab.health_check("http://example.com/").ok
    assert not lab.health_check("http://shop.lab:0/").ok


def test_https_tcp_faults_target_port_443(monkeypatch):
    lab = DockerLab()
    calls = []
    monkeypatch.setattr(
        lab,
        "_run",
        lambda *args, **kwargs: calls.append(args) or {"exit_code": 0},
    )
    assert lab.inject(FaultSpec("T2", {"port": 443})).ok
    assert calls == [
        (
            "web",
            "iptables",
            "-A",
            "NETRUNNER",
            "-p",
            "tcp",
            "--dport",
            "443",
            "-j",
            "REJECT",
            "--reject-with",
            "tcp-reset",
        )
    ]


def test_b1_injection_follows_tls_settings_but_precedes_tcp_filters():
    faults = [
        FaultSpec("T2", {"port": 443}),
        FaultSpec("B1", {"domain": "shop.lab"}),
        FaultSpec("S1", {}),
    ]
    assert [fault.id for fault in order_faults_for_injection(faults)] == ["S1", "B1", "T2"]


@pytest.mark.parametrize("dns_id", ["D1", "D2", "B2"])
@pytest.mark.parametrize("path_id", ["D4", "N1", "N2"])
def test_dns_configuration_is_verified_before_impairing_network(dns_id, path_id):
    dns = FaultSpec(dns_id)
    path = FaultSpec(path_id)
    assert order_faults_for_injection([path, dns]) == [dns, path]
    assert order_faults_for_injection([dns, path]) == [dns, path]


def test_d2_allows_other_lab_hosts(monkeypatch):
    lab = DockerLab()
    calls = []
    monkeypatch.setattr(
        lab, "_set_dns", lambda domain, ip: calls.append((domain, ip)) or {"exit_code": 0}
    )
    for ip in (lab.hosts["dns"], lab.hosts["alt_dns"], lab.hosts["router"]):
        assert lab.inject(FaultSpec("D2", {"domain": "shop.lab", "ip": ip})).ok
    assert calls == [("shop.lab", lab.hosts[name]) for name in ("dns", "alt_dns", "router")]


def test_d1_validates_domain_before_injection(monkeypatch):
    lab = DockerLab()
    calls = []
    monkeypatch.setattr(lab, "_set_dns", lambda domain: calls.append(domain) or {"exit_code": 0})
    assert not lab.inject(FaultSpec("D1", {"domain": "example.com"})).ok
    assert lab.inject(FaultSpec("D1", {"domain": "shop.lab"})).ok
    assert calls == ["shop.lab"]


def test_reset_attempts_firewall_even_if_dns_fails(monkeypatch):
    lab = DockerLab()
    calls = []
    monkeypatch.setattr(lab, "_set_dns", lambda: {"exit_code": 1})
    monkeypatch.setattr(lab, "_set_cert", lambda cert: {"exit_code": 0})
    monkeypatch.setattr(lab, "_set_redirect", lambda enabled: {"exit_code": 0})
    monkeypatch.setattr(lab, "_run", lambda *args, **kw: calls.append(args) or {"exit_code": 0})
    assert not lab.reset().ok
    assert calls[0] == ("client", "sh", "/stop-capture.sh")
    assert calls[1] == ("client", "sh", "/stop-load.sh")
    assert calls[2][:3] == ("client", "sh", "-c")
    assert ("router", "iptables", "-F", "NETRUNNER") in calls
    assert ("web", "iptables", "-F", "NETRUNNER") in calls
    assert any(call[:2] == ("backend", "sh") for call in calls)


def test_d3_accepts_no_parameters(monkeypatch):
    lab = DockerLab()
    calls = []
    monkeypatch.setattr(lab, "_run", lambda *args, **kw: calls.append(args) or {"exit_code": 0})
    assert not lab.inject(FaultSpec("D3", {"x": 1})).ok
    assert lab.inject(FaultSpec("D3", {})).ok
    assert calls == [
        (
            "router",
            "iptables",
            "-A",
            "NETRUNNER",
            "-p",
            "udp",
            "-d",
            lab.hosts["dns"],
            "--dport",
            "53",
            "-j",
            "DROP",
        )
    ]


def test_timeout_preserves_partial_output(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(
            args[0], 1, output=b"partial output", stderr=b"partial error"
        )

    monkeypatch.setattr(subprocess, "run", timeout)
    result = DockerLab()._run("client", "curl")
    assert result["exit_code"] is None
    assert result["stdout"] == "partial output" and result["stderr"] == "partial error"


def test_probe_commands_and_failures(monkeypatch):
    lab = DockerLab()
    calls = []

    def run(*args, **kwargs):
        calls.append(args)
        if args[1] == "dig":
            return {
                "exit_code": 0,
                "stdout": "ANSWER: 1\nQuery time: 3 msec",
                "stderr": "",
                "elapsed_ms": 4,
            }
        return {
            "exit_code": 7,
            "stdout": (
                "http_code=000\ntime_namelookup=0\ntime_connect=0\ntime_appconnect=0\n"
                "time_starttransfer=0\ntime_total=0"
            ),
            "stderr": "Connection refused",
            "elapsed_ms": 5,
        }

    monkeypatch.setattr(lab, "_run", run)
    dig = lab.run_probe("dig", {"domain": "shop.lab", "server": "alt_dns"})
    curl = lab.run_probe("curl", {"url": "http://shop.lab/", "resolve_ip": "10.20.0.10"})
    assert dig.ok and not missing_parts("dig", dig.output)
    assert "@10.20.0.54" in calls[0]
    assert curl.ok and not missing_parts("curl", curl.output)
    assert "Connection refused" in curl.output and "-v" in calls[1]
    assert "shop.lab:80:10.20.0.10" in calls[1]
    assert not lab.run_probe("curl", {"url": "http://example.com/"}).ok
    assert not lab.run_probe("unknown", {}).ok
    monkeypatch.setattr(
        lab,
        "_run",
        lambda *a, **kw: {"exit_code": None, "stdout": "", "stderr": "", "elapsed_ms": 1},
    )
    assert not lab.run_probe("curl", {"url": "http://shop.lab/"}).ok


def test_d1_with_n2_retries_until_nxdomain_is_observed(monkeypatch, tmp_path):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults = [FaultSpec("D1", {"domain": scenario.domain})]
    pcap = tmp_path / "d1.pcap"
    pcap.touch()
    responses = iter(
        [
            {"exit_code": 28, "stdout": "", "stderr": "Operation timed out"},
            {"exit_code": 6, "stdout": "", "stderr": "Could not resolve host"},
        ]
    )
    curl_calls = []

    monkeypatch.setattr(
        lab,
        "_dns",
        lambda *args, **kwargs: {
            "exit_code": 0,
            "stdout": lab.config["web_ip"],
            "stderr": "",
        },
    )
    monkeypatch.setattr(
        lab, "_curl", lambda *args, **kwargs: curl_calls.append(args) or next(responses)
    )
    monkeypatch.setattr(
        lab,
        "_run",
        lambda *args, **kwargs: {
            "exit_code": 0,
            "stdout": "status: NXDOMAIN",
            "stderr": "",
        },
    )
    monkeypatch.setattr(
        lab,
        "_capture",
        lambda *args: ({"exit_code": 0, "packets": 1, "stdout": "#1 packet"}, str(pcap)),
    )

    result = lab.verify_symptom(scenario, co_faults=(FaultSpec("N2", {"loss_pct": 10}),))

    assert result.ok, result.observations
    assert len(curl_calls) == 2
    assert [attempt["exit_code"] for attempt in result.observations["curl_attempts"]] == [28, 6]


def test_d4_with_n2_uses_median_of_five_dns_timings(monkeypatch, tmp_path):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults = [FaultSpec("D4", {"domain": scenario.domain, "delay_ms": 100})]
    pcap = tmp_path / "d4.pcap"
    pcap.touch()
    alternate_timings = iter([3, 4, 900, 5, 6])
    timed_calls = []

    monkeypatch.setattr(
        lab,
        "_dns",
        lambda *args, **kwargs: {
            "exit_code": 0,
            "stdout": lab.config["web_ip"],
            "stderr": "",
        },
    )
    monkeypatch.setattr(
        lab,
        "_curl",
        lambda *args, **kwargs: {"exit_code": 0, "stdout": "200 0 0 0", "stderr": ""},
    )

    def timed_dns(server, *args, **kwargs):
        elapsed = 100 if server == lab.hosts["dns"] else next(alternate_timings)
        timed_calls.append(server)
        return {
            "exit_code": 0,
            "stdout": f"shop.lab. 0 IN A {lab.config['web_ip']}\n;; Query time: {elapsed} msec",
            "stderr": "",
        }

    monkeypatch.setattr(lab, "_dns_timed", timed_dns)
    monkeypatch.setattr(
        lab,
        "_capture",
        lambda *args: ({"exit_code": 0, "packets": 1, "stdout": "#1 packet"}, str(pcap)),
    )

    result = lab.verify_symptom(scenario, co_faults=(FaultSpec("N2", {"loss_pct": 10}),))

    assert result.ok, result.observations
    assert len(timed_calls) == 10
    assert "Query time: 100 msec" in result.observations["timed_dns"]["stdout"]
    assert "Query time: 5 msec" in result.observations["alternate_timed_dns"]["stdout"]
    assert len(result.observations["timed_dns_samples"]) == 5
    assert len(result.observations["alternate_timed_dns_samples"]) == 5


@pytest.mark.parametrize(
    ("with_b2", "answer", "expected"),
    [
        (False, "web", True),
        (False, None, False),
        (False, "block_page", False),
        (True, "web", False),
        (True, "block_page", True),
    ],
)
def test_d4_requires_expected_address_in_timed_answer(
    monkeypatch, tmp_path, with_b2, answer, expected
):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults = [FaultSpec("D4", {"delay_ms": 100})]
    primary = lab.hosts["dns"]
    web_ip = lab.config["web_ip"]
    block_ip = lab.hosts["block_page"]
    co_faults = (FaultSpec("B2", {"block_ip": block_ip}),) if with_b2 else ()
    pcap = tmp_path / "d4.pcap"
    pcap.touch()
    monkeypatch.setattr(
        lab,
        "_dns",
        lambda server, *args: {
            "exit_code": 0,
            "stdout": block_ip if with_b2 and server == primary else web_ip,
        },
    )

    def timed_dns(server, *args):
        if server == primary and answer is None:
            return {"exit_code": 0, "stdout": "status: NXDOMAIN\n;; Query time: 100 msec"}
        ip = block_ip if server == primary and answer == "block_page" else web_ip
        elapsed = 100 if server == primary else 1
        return {"exit_code": 0, "stdout": f"shop.lab. 0 IN A {ip}\n;; Query time: {elapsed} msec"}

    monkeypatch.setattr(lab, "_dns_timed", timed_dns)
    monkeypatch.setattr(lab, "_curl", lambda *a, **kw: {"exit_code": 0, "stdout": "200"})
    monkeypatch.setattr(
        lab, "_capture", lambda *a: ({"exit_code": 0, "packets": 1, "stdout": ""}, str(pcap))
    )
    assert lab.verify_symptom(scenario, co_faults=co_faults).ok is expected


def test_d4_dns_timeout_covers_its_own_delay_plus_n1(monkeypatch, tmp_path):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults = [FaultSpec("D4", {"delay_ms": 3000})]
    n1 = FaultSpec("N1", {"delay_ms": 2000, "jitter_ms": 500})
    pcap = tmp_path / "d4.pcap"
    pcap.touch()
    timeouts = []
    monkeypatch.setattr(lab, "_dns", lambda *a, **kw: {"exit_code": 0, "stdout": "x"})
    monkeypatch.setattr(lab, "_curl", lambda *a, **kw: {"exit_code": 0, "stdout": "200"})
    monkeypatch.setattr(lab, "_run", lambda *a, **kw: {"exit_code": 0, "stdout": ""})

    def timed_dns(server, domain, timeout, *args):
        timeouts.append(timeout)
        return {"exit_code": 9, "stdout": ";; communications error: timed out"}

    monkeypatch.setattr(lab, "_dns_timed", timed_dns)
    monkeypatch.setattr(
        lab, "_capture", lambda *a: ({"exit_code": 0, "packets": 1, "stdout": ""}, str(pcap))
    )
    lab.verify_symptom(scenario, co_faults=(n1,))
    # 한 번의 질의가 D4 지연과 N1 지연·지터를 모두 겪어도 dig가 기다려야 한다.
    assert timeouts and min(timeouts) * 1000 > 3000 + 2000 + 500


@pytest.mark.parametrize(
    ("rst_line", "expected"),
    [
        # B1 확인 때 열린 옛 연결에 서버가 늦게 FIN을 보내고 클라이언트가 RST로 답한 경우
        ("{client}.53206 > {web}.443: Flags [R], seq 1, win 0, length 0", True),
        ("{web}.443 > {client}.40000: Flags [R.], seq 0, ack 2, win 0, length 0", False),
    ],
)
def test_t1_ignores_client_resets_and_rejects_server_resets(
    monkeypatch, tmp_path, rst_line, expected
):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    scenario.target_url = "https://shop.lab/"
    scenario.faults = [FaultSpec("T1", {"port": 443})]
    web, client = lab.config["web_ip"], "10.21.0.2"
    pcap = tmp_path / "t1.pcap"
    pcap.touch()
    capture = "\n".join(
        [
            f"1 01:49:33.1 IP {client}.40000 > {web}.443: Flags [S], seq 9, win 64240, length 0",
            f"2 01:49:33.9 IP {web}.443 > {client}.53206: Flags [F.], seq 0, ack 1, length 0",
            "3 01:49:34.0 IP " + rst_line.format(client=client, web=web),
        ]
    )
    monkeypatch.setattr(lab, "_dns", lambda *a, **kw: {"exit_code": 0, "stdout": web})
    monkeypatch.setattr(
        lab, "_curl", lambda *a, **kw: {"exit_code": 28, "stdout": "000", "stderr": ""}
    )
    monkeypatch.setattr(
        lab,
        "_capture",
        lambda *a: ({"exit_code": 0, "packets": 3, "stdout": capture}, str(pcap)),
    )
    assert lab.verify_symptom(scenario).ok is expected


@pytest.mark.parametrize(
    ("configured", "transmitted", "loss", "expected"),
    [(30, 100, 1, False), (30, 100, 28, True), (30, 100, 80, False), (1, 900, 0.5, True)],
)
def test_n2_checks_measured_loss_against_configured_rate(
    monkeypatch, tmp_path, configured, transmitted, loss, expected
):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults = [FaultSpec("N2", {"loss_pct": configured})]
    pcap = tmp_path / "n2.pcap"
    pcap.touch()
    monkeypatch.setattr(lab, "_dns", lambda *a: {"exit_code": 0, "stdout": lab.config["web_ip"]})
    monkeypatch.setattr(lab, "_curl", lambda *a: {"exit_code": 0, "stdout": "200"})
    monkeypatch.setattr(
        lab, "_capture", lambda *a: ({"exit_code": 0, "packets": 1, "stdout": ""}, str(pcap))
    )

    def ping(service, command, *args, timeout):
        assert service == "client" and command == "ping"
        assert int(args[args.index("-c") + 1]) == transmitted
        assert timeout > int(args[args.index("-w") + 1])
        received = transmitted - round(transmitted * loss / 100)
        return {
            "exit_code": 0,
            "stdout": f"{transmitted} packets transmitted, {received} packets received, "
            f"{int(loss)}% packet loss",
        }

    monkeypatch.setattr(lab, "_run", ping)
    result = lab.verify_symptom(scenario)
    assert result.ok is expected
    assert len(result.observations["ping_samples"]) == 1


def test_capture_probe_returns_record(monkeypatch):
    lab = DockerLab()
    monkeypatch.setattr(
        lab,
        "_capture",
        lambda url: (
            {"exit_code": 0, "output": "#1 packet", "elapsed_ms": 2, "packets": 1},
            "/private/test.pcap",
        ),
    )
    result = lab.run_probe("capture", {"url": "http://shop.lab/"})
    assert result.ok and result.packets == 1 and result.file == "/private/test.pcap"
    assert not missing_parts("capture", result.output)


def test_dns_waits_for_expected_answers(monkeypatch):
    lab = DockerLab()
    calls = []
    monkeypatch.setattr(
        lab,
        "_run",
        lambda *a, **kw: calls.append(a) or {"exit_code": 0, "stderr": ""},
    )
    answers = iter(["10.20.0.10", "10.20.0.10", "10.20.0.99", "10.20.0.10"])
    monkeypatch.setattr(lab, "_dns", lambda *a: {"exit_code": 0, "stdout": next(answers)})
    assert lab._set_dns("shop.lab", "10.20.0.99")["exit_code"] == 0
    assert 'su-exec dnsmasq kill -HUP "$(cat /tmp/dnsmasq.pid)"' in calls[0][3]


def test_n4_keeps_load_active_after_symptom_verification(monkeypatch, tmp_path):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults = [FaultSpec("N4", {"rate_kbit": 256})]
    events = []
    ping_outputs = iter(
        [
            "\n".join("64 bytes from web: time=1 ms" for _ in range(20)),
            "\n".join("64 bytes from web: time=20 ms" for _ in range(20)),
        ]
    )
    pcap = tmp_path / "n4.pcap"
    pcap.touch()

    monkeypatch.setattr(
        lab,
        "_dns",
        lambda server, domain, timeout=2: {
            "exit_code": 0,
            "stdout": lab.config["web_ip"],
        },
    )
    monkeypatch.setattr(
        lab,
        "_curl",
        lambda *a: {"exit_code": 0, "stdout": "200 0 0 0", "stderr": ""},
    )

    def run(*args, **kwargs):
        if args[:2] == ("client", "curl"):
            return {"exit_code": 0, "stdout": "0.001 2.100 65536", "stderr": ""}
        events.append("ping")
        return {"exit_code": 0, "stdout": next(ping_outputs), "stderr": ""}

    monkeypatch.setattr(lab, "_run", run)
    monkeypatch.setattr(lab, "_stop_load", lambda: events.append("stop") or {"exit_code": 0})
    monkeypatch.setattr(lab, "_start_load", lambda: events.append("start") or {"exit_code": 0})
    monkeypatch.setattr(
        lab,
        "_capture",
        lambda url: (
            {"exit_code": 0, "packets": 1, "stdout": "#1 packet"},
            str(pcap),
        ),
    )

    result = lab.verify_symptom(scenario)

    assert result.ok, result.observations
    assert events == ["stop", "ping", "start", "ping"]


@pytest.mark.parametrize(
    "blocked_exit,packet,expected",
    [
        (7, "target_reset", True),
        (7, "other_reset", False),
        (7, "target_syn_and_other_reset", False),
        (28, "target_syn", False),
    ],
)
@pytest.mark.parametrize("with_b1", [False, True])
def test_https_b2_requires_refusal_from_blockpage(
    monkeypatch, tmp_path, blocked_exit, packet, expected, with_b1
):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.target_url = "https://shop.lab/"
    block_ip = lab.hosts["block_page"]
    scenario.faults = [FaultSpec("B2", {"domain": "shop.lab", "block_ip": block_ip})]
    packet_output = {
        "target_reset": f"#1 12:00:00.000000 IP {block_ip}.443 > 10.21.0.2.12345: Flags [R.]",
        "other_reset": "#1 12:00:00.000000 IP 10.20.0.99.443 > 10.21.0.2.12345: Flags [R.]",
        "target_syn_and_other_reset": (
            f"#1 12:00:00.000000 IP 10.21.0.2.12345 > {block_ip}.443: Flags [S]\n"
            "#2 12:00:00.000100 IP 10.20.0.99.443 > 10.21.0.2.12345: Flags [R.]"
        ),
        "target_syn": f"#1 12:00:00.000000 IP 10.21.0.2.12345 > {block_ip}.443: Flags [S]",
    }[packet]
    pcap = tmp_path / "b2.pcap"
    pcap.touch()

    monkeypatch.setattr(
        lab,
        "_dns",
        lambda server, *a: {
            "exit_code": 0,
            "stdout": block_ip if server == lab.hosts["dns"] else lab.config["web_ip"],
        },
    )
    monkeypatch.setattr(
        lab,
        "_curl",
        lambda *a, **kw: {"exit_code": blocked_exit, "stdout": "", "stderr": ""},
    )
    monkeypatch.setattr(
        lab,
        "_run",
        lambda *a, **kw: {
            "exit_code": blocked_exit,
            "stdout": "",
            "stderr": "Connection refused",
        },
    )
    monkeypatch.setattr(
        lab,
        "_capture",
        lambda *a: (
            {"exit_code": 0, "packets": 1, "stdout": packet_output},
            str(pcap),
        ),
    )

    co_faults = (FaultSpec("B1", {"domain": scenario.domain}),) if with_b1 else ()
    result = lab.verify_symptom(scenario, co_faults=co_faults)

    assert result.ok is expected, result.observations


def test_capture_numbers_packets_and_always_cleans_up(monkeypatch, tmp_path):
    lab = DockerLab()
    calls = []
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    def copy(_cmd, **kwargs):
        kwargs["stdout"].write(b"pcap")
        return subprocess.CompletedProcess(_cmd, 0)

    monkeypatch.setattr(subprocess, "run", copy)

    def run(service, *args, **kwargs):
        calls.append(args)
        if args[:2] == ("sh", "-c"):
            return {
                "exit_code": 0,
                "stdout": "netrunner-capture-v2\n    1 packet one\n    2 packet two\n",
                "stderr": "",
            }
        return {"exit_code": 0}

    monkeypatch.setattr(lab, "_run", run)
    result, path = lab._capture("http://shop.lab/")
    assert result["packets"] == 2
    assert result["output"] == "#1 packet one\n#2 packet two\n"
    assert Path(path).read_bytes() == b"pcap"
    if os.name == "posix":
        assert Path(path).stat().st_mode & 0o777 == 0o600
    assert ("sh", "/stop-capture.sh") in calls
    assert calls[-1][0:2] == ("rm", "-f")


def test_capture_copy_failure_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    lab = DockerLab()
    monkeypatch.setattr(
        lab,
        "_run",
        lambda *a, **kw: {"exit_code": 0, "stdout": "netrunner-capture-v2\n", "stderr": ""},
    )
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a[0], 1))
    result, path = lab._capture("http://shop.lab/")
    assert result["exit_code"] == 1
    assert not Path(path).exists()


def test_capture_rejects_an_old_image(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    lab = DockerLab()
    monkeypatch.setattr(
        lab, "_run", lambda *a, **kw: {"exit_code": 0, "stdout": "    1 packet\n", "stderr": ""}
    )
    result, path = lab._capture("http://shop.lab/")
    assert result["exit_code"] == 1
    assert "이미지를 다시 빌드" in result["stderr"]
    assert not Path(path).exists()


def test_lab_check_recovers_dirty_start(monkeypatch, tmp_path):
    scenario_dir = tmp_path / "input"
    scenario_dir.mkdir()
    source = ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json"
    (scenario_dir / source.name).write_text(source.read_text())

    class FakeLab:
        def __init__(self, config):
            self.checks = iter([False, True, True])

        def health_check(self, url):
            return LabResult(next(self.checks))

        def inject(self, fault):
            return LabResult(True)

        def verify_symptom(self, scenario):
            return LabResult(True)

        def reset(self):
            return LabResult(True)

    monkeypatch.setattr("netrunner.__main__.DockerLab", FakeLab)
    args = SimpleNamespace(lab=ROOT / "config/lab.json", dir=scenario_dir, out=tmp_path, repeat=1)
    assert cmd_lab_check(args) == 0
    steps = json.loads(next(tmp_path.glob("*.jsonl")).read_text())["steps"]
    assert not steps["health_check_initial"]["ok"] and steps["health_check"]["ok"]


def test_lab_check_records_injection_and_reset_exceptions(monkeypatch, tmp_path):
    scenario_dir = tmp_path / "input"
    scenario_dir.mkdir()
    source = ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json"
    (scenario_dir / source.name).write_text(source.read_text())

    class FakeLab:
        def health_check(self, url):
            return LabResult(True)

        def inject(self, fault):
            raise RuntimeError("injection failed")

        def reset(self):
            raise OSError("reset failed")

    monkeypatch.setattr("netrunner.__main__.DockerLab", lambda *a: FakeLab())
    args = SimpleNamespace(lab=ROOT / "config/lab.json", dir=scenario_dir, out=tmp_path, repeat=1)
    assert cmd_lab_check(args) == 1
    steps = json.loads(next(tmp_path.glob("*.jsonl")).read_text())["steps"]
    assert steps["error"] == {"ok": False, "detail": "RuntimeError: injection failed"}
    assert steps["reset"] == {"ok": False, "detail": "OSError: reset failed"}
    assert steps["health_check_after"]["ok"]


def test_validate_combo_observability_handles_path_and_https_masking():
    info = LabInfo.load(ROOT / "config/lab.json")
    base = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    cases = [
        ([FaultSpec("T2", {"port": 80}), FaultSpec("H1")], [True, False]),
        ([FaultSpec("H1"), FaultSpec("T2", {"port": 80})], [False, True]),
        (
            [FaultSpec("D1", {"domain": "shop.lab"}), FaultSpec("N1", {"delay_ms": 80})],
            [True, True],
        ),
    ]
    for faults, expected in cases:
        base.faults = faults
        assert validate(base, info).observable == expected
    base.target_url = "https://shop.lab/"
    base.faults = [FaultSpec("H1"), FaultSpec("S1")]
    assert validate(base, info).observable == [False, True]


def test_verify_combo_serializes_per_fault_evidence(monkeypatch):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    scenario.faults = [FaultSpec("N1", {"delay_ms": 80}), FaultSpec("H1")]
    monkeypatch.setattr(
        lab,
        "_run",
        lambda *args, **kwargs: {
            "exit_code": 0,
            "stdout": "\n".join("64 bytes from web: time=80 ms" for _ in range(4)),
            "stderr": "",
        },
    )
    verified_faults = []

    def verify(single, **kwargs):
        verified_faults.append(single.faults[0].id)
        assert [item.id for item in kwargs["co_faults"]] == ["N1"]
        return LabResult(True, "stub verification", {"fault_id": single.faults[0].id})

    monkeypatch.setattr(lab, "verify_symptom", verify)
    result = lab._verify_combo_symptoms(scenario, {"N1": True, "H1": True})
    serialized = asdict(result)
    checks = serialized["observations"]["fault_checks"]

    assert serialized["ok"] and serialized["observations"]["observable_faults"] == ["N1", "H1"]
    assert verified_faults == ["H1"]
    assert checks["N1"]["observable"] and checks["N1"]["verified"]
    assert checks["N1"]["result"]["detail"] == "N1 증상 재현"
    assert checks["H1"]["observable"] and checks["H1"]["verified"]
    assert checks["H1"]["result"]["detail"] == "stub verification"


def test_lab_check_combo_injects_all_and_records_per_fault(monkeypatch, tmp_path):
    scenario_dir = tmp_path / "input"
    scenario_dir.mkdir()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    scenario.faults = [FaultSpec("T2", {"port": 80}), FaultSpec("H1")]
    (scenario_dir / "combo.scenario.json").write_text(json.dumps(asdict(scenario)))

    class FakeLab:
        def __init__(self, config):
            self.injected = []

        def health_check(self, url):
            return LabResult(True)

        def inject(self, fault):
            self.injected.append(fault.id)
            return LabResult(True)

        def verify_symptom(self, scenario):
            assert self.injected == ["H1", "T2"]
            return LabResult(True, observations={"fault_checks": {"H1": {"masked": True}}})

        def reset(self):
            return LabResult(True)

    monkeypatch.setattr("netrunner.__main__.DockerLab", FakeLab)
    args = SimpleNamespace(lab=ROOT / "config/lab.json", dir=scenario_dir, out=tmp_path, repeat=1)
    assert cmd_lab_check(args) == 0
    steps = json.loads(next(tmp_path.glob("*.jsonl")).read_text())["steps"]
    assert [item["fault_id"] for item in steps["inject_faults"]] == ["H1", "T2"]
    assert steps["verify_symptom"]["ok"]


def test_lab_check_rejects_n1_n2_before_constructing_docker_lab(monkeypatch, tmp_path):
    scenario_dir = tmp_path / "input"
    scenario_dir.mkdir()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    scenario.faults = [
        FaultSpec("N1", {"delay_ms": 80}),
        FaultSpec("N2", {"loss_pct": 10}),
    ]
    (scenario_dir / "collision.scenario.json").write_text(json.dumps(asdict(scenario)))

    def fail_construct(*args):
        pytest.fail("DockerLab must not be constructed for the N1+N2 collision")

    monkeypatch.setattr("netrunner.__main__.DockerLab", fail_construct)
    args = SimpleNamespace(lab=ROOT / "config/lab.json", dir=scenario_dir, out=tmp_path, repeat=1)
    assert cmd_lab_check(args) == 1


def test_lab_check_rejects_nonfixed_combos_before_constructing_docker_lab(monkeypatch, tmp_path):
    scenario_dir = tmp_path / "input"
    scenario_dir.mkdir()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    scenario.origin = "breaker"
    scenario.faults = [FaultSpec("D1", {"domain": "shop.lab"}), FaultSpec("T2", {"port": 80})]
    (scenario_dir / "breaker_combo.scenario.json").write_text(json.dumps(asdict(scenario)))

    monkeypatch.setattr(
        "netrunner.__main__.DockerLab",
        lambda *args: pytest.fail("non-fixed combos must be rejected before DockerLab"),
    )
    args = SimpleNamespace(lab=ROOT / "config/lab.json", dir=scenario_dir, out=tmp_path, repeat=1)
    assert cmd_lab_check(args) == 1


def test_lab_check_partial_combo_injection_still_resets_and_skips_verification(
    monkeypatch, tmp_path
):
    scenario_dir = tmp_path / "input"
    scenario_dir.mkdir()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    scenario.faults = [FaultSpec("H1"), FaultSpec("T2", {"port": 80})]
    (scenario_dir / "partial.scenario.json").write_text(json.dumps(asdict(scenario)))

    class FakeLab:
        def __init__(self, config):
            self.events = []

        def health_check(self, url):
            self.events.append("health")
            return LabResult(True)

        def inject(self, fault):
            self.events.append(f"inject:{fault.id}")
            return LabResult(fault.id == "H1")

        def verify_symptom(self, *args):
            pytest.fail("verification must not run after partial injection")

        def reset(self):
            self.events.append("reset")
            return LabResult(True)

    instances = []

    def construct(config):
        lab = FakeLab(config)
        instances.append(lab)
        return lab

    monkeypatch.setattr("netrunner.__main__.DockerLab", construct)
    args = SimpleNamespace(lab=ROOT / "config/lab.json", dir=scenario_dir, out=tmp_path, repeat=1)
    assert cmd_lab_check(args) == 1
    assert instances[0].events == ["health", "inject:H1", "inject:T2", "reset", "health"]
    steps = json.loads(next(tmp_path.glob("*.jsonl")).read_text())["steps"]
    assert "verify_symptom" not in steps
    assert steps["reset"]["ok"] and steps["health_check_after"]["ok"]


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
def test_real_probe_outputs():
    lab = DockerLab()
    for tool, args in (
        ("dig", {"domain": "shop.lab", "server": "dns"}),
        ("dig", {"domain": "shop.lab", "server": "alt_dns"}),
        ("curl", {"url": "http://shop.lab/"}),
        ("capture", {"url": "http://shop.lab/"}),
        ("openssl", {"host": "shop.lab"}),
        ("ping", {"host": "10.20.0.10", "count": 2}),
        ("tracepath", {"host": "10.20.0.10"}),
    ):
        result = lab.run_probe(tool, args)
        assert result.ok, result.error
        assert not missing_parts(tool, result.output)


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize("service", ["web", "client", "backend"])
def test_services_run_without_root(service):
    result = DockerLab()._run(service, "sh", "-c", "awk '/^Uid:/ {print $2}' /proc/1/status")
    assert result["exit_code"] == 0 and result["stdout"].strip() not in ("", "0")


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize("filename", ["r1_dns_old_ip", "r2_tcp_refused"])
def test_real_lab_recovers_after_each_fault(filename):
    lab = DockerLab()
    path = ROOT / "fixtures" / "first_integration" / f"{filename}.scenario.json"
    scenario = Scenario.from_dict(read_json(path))
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
        assert Path(result.observations["pcap"]).is_file()
        assert result.observations["capture"]["packets"] > 0
        assert result.observations["capture"]["output"].startswith("#1 ")
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
def test_real_combo_symptom_checks_each_visible_fault():
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    scenario.faults = [
        FaultSpec("D1", {"domain": "shop.lab"}),
        FaultSpec("N1", {"delay_ms": 80}),
    ]
    try:
        assert lab.health_check(scenario.target_url).ok
        for fault in scenario.faults:
            assert lab.inject(fault).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
        checks = result.observations["fault_checks"]
        assert checks["D1"]["observable"] and checks["D1"]["verified"]
        assert checks["N1"]["observable"] and checks["N1"]["verified"]
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize(
    "filename",
    [
        "fs01_d1_shop",
        "fs02_d1_news",
        "fs05_d3_shop",
        "fs06_d3_news",
        "fs12_n1_shop",
        "fs13_n1_news",
    ],
)
def test_real_dns_fault_recovers(filename):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/fixed_set" / f"{filename}.scenario.json")
    )
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize(
    "fault",
    [
        FaultSpec("T1", {"port": 80}),
        FaultSpec("N2", {"loss_pct": 30}),
        FaultSpec("N3", {"min_size": 576}),
        FaultSpec("N3", {"min_size": 1500}),
        FaultSpec("H2", {}),
    ],
)
def test_real_extra_fault_recovers(fault):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    scenario.faults = [fault]
    try:
        assert lab.health_check(scenario.target_url).ok
        if fault.id == "N3":
            assert lab._curl("http://shop.lab/large")["exit_code"] == 0
        assert lab.inject(scenario.faults[0]).ok
        if fault.id == "N3":
            probe = lab.run_probe(
                "ping", {"host": "shop.lab", "count": 2, "size": fault.params["min_size"] - 28}
            )
            assert probe.ok and "100% packet loss" in probe.output
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize(
    "filename", ["fs19_s1_shop", "fs20_s1_news", "fs23_h1_shop", "fs24_h1_news"]
)
def test_real_web_fault_recovers(filename):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/fixed_set" / f"{filename}.scenario.json")
    )
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize(
    "domain,cert_domain", [("shop.lab", "news.lab"), ("news.lab", "shop.lab")]
)
def test_real_s2_recovers(domain, cert_domain):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/fixed_set/fs19_s1_shop.scenario.json")
    )
    scenario.target_url = f"https://{domain}/"
    scenario.faults = [FaultSpec("S2", {"cert_domain": cert_domain})]
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize("delay_ms", [100, 3000])
def test_real_d4_recovers(delay_ms):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults = [FaultSpec("D4", {"domain": scenario.domain, "delay_ms": delay_ms})]
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
        assert (
            int(result.observations["timed_dns"]["stdout"].split("Query time: ")[1].split()[0])
            >= delay_ms * 0.75
        )
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
def test_real_n4_recovers():
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults = [FaultSpec("N4", {"rate_kbit": 256})]
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
        running = lab._run(
            "client",
            "sh",
            "-c",
            'pid=$(cat /tmp/netrunner-load.pid); kill -0 "$pid"',
        )
        assert running["exit_code"] == 0
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize("domain", ["shop.lab", "news.lab"])
def test_real_b1_recovers(domain):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/fixed_set/fs19_s1_shop.scenario.json")
    )
    scenario.target_url = f"https://{domain}/"
    scenario.faults = [FaultSpec("B1", {"domain": domain})]
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize("domain", ["shop.lab", "news.lab"])
@pytest.mark.parametrize("scheme", ["http", "https"])
def test_real_b2_recovers(domain, scheme):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.target_url = f"{scheme}://{domain}/"
    scenario.faults = [FaultSpec("B2", {"domain": domain, "block_ip": lab.hosts["block_page"]})]
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
        if scheme == "https":
            assert result.observations["block_page"]["exit_code"] == 7
            assert "Flags [R" in result.observations["capture"]["stdout"]
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize("fault_id", ["B1", "B2"])
def test_real_blocking_fault_with_maximum_n1_through_referee(fault_id):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/fixed_set/fs19_s1_shop.scenario.json")
    )
    params = {"domain": "shop.lab"}
    if fault_id == "B2":
        params["block_ip"] = lab.hosts["block_page"]
    scenario.faults = [
        FaultSpec(fault_id, params),
        FaultSpec("N1", {"delay_ms": 2000, "jitter_ms": 500}),
    ]
    diagnosis = {"round_id": "test", "model": "test", "method": "C", "findings": [], "trace": []}
    record = Referee(lab, ReplayDiagnoser([diagnosis]), lab.lab_info).run_round(scenario)
    assert record["status"] == "scored", record["lab_log"]
    assert record["reset_verified"]
    assert next(step for step in record["lab_log"] if step["step"] == "verify_symptom")["ok"]


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
@pytest.mark.parametrize(
    "case",
    [
        "b1_s1",
        "b1_s2",
        "b1_h1_n2",
        "b1_h2",
        "b1_t1",
        "b1_t2",
        "b1_d1",
        "b1_d2_s1",
        "b1_d3_h1",
        "b1_b2",
        "b2_n2",
        "b1_d4_n1",
        "b2_d4_n1",
    ],
)
def test_real_broad_blocking_composites_through_referee(case):
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/fixed_set/fs19_s1_shop.scenario.json")
    )
    scenario.target_url = "https://shop.lab/"
    if case == "b1_s1":
        faults = [FaultSpec("B1", {"domain": "shop.lab"}), FaultSpec("S1", {})]
    elif case == "b1_s2":
        faults = [
            FaultSpec("B1", {"domain": "shop.lab"}),
            FaultSpec("S2", {"cert_domain": "news.lab"}),
        ]
    elif case == "b1_h1_n2":
        faults = [
            FaultSpec("B1", {"domain": "shop.lab"}),
            FaultSpec("H1", {}),
            FaultSpec("N2", {"loss_pct": 30}),
        ]
    elif case == "b1_h2":
        faults = [FaultSpec("B1", {"domain": "shop.lab"}), FaultSpec("H2", {})]
    elif case == "b1_t2":
        faults = [FaultSpec("B1", {"domain": "shop.lab"}), FaultSpec("T2", {"port": 443})]
    elif case == "b1_t1":
        faults = [FaultSpec("B1", {"domain": "shop.lab"}), FaultSpec("T1", {"port": 443})]
    elif case == "b1_d1":
        faults = [
            FaultSpec("B1", {"domain": "shop.lab"}),
            FaultSpec("D1", {"domain": "shop.lab"}),
        ]
    elif case == "b1_d2_s1":
        faults = [
            FaultSpec("B1", {"domain": "shop.lab"}),
            FaultSpec("D2", {"domain": "shop.lab", "ip": "10.20.0.99"}),
            FaultSpec("S1", {}),
        ]
    elif case == "b1_d3_h1":
        faults = [
            FaultSpec("B1", {"domain": "shop.lab"}),
            FaultSpec("D3", {}),
            FaultSpec("H1", {}),
        ]
    elif case == "b1_b2":
        faults = [
            FaultSpec("B1", {"domain": "shop.lab"}),
            FaultSpec("B2", {"domain": "shop.lab", "block_ip": lab.hosts["block_page"]}),
        ]
    elif case == "b2_n2":
        faults = [
            FaultSpec("B2", {"domain": "shop.lab", "block_ip": lab.hosts["block_page"]}),
            FaultSpec("N2", {"loss_pct": 30}),
        ]
    elif case == "b1_d4_n1":
        faults = [
            FaultSpec("B1", {"domain": "shop.lab"}),
            FaultSpec("D4", {"delay_ms": 3000}),
            FaultSpec("N1", {"delay_ms": 2000, "jitter_ms": 500}),
        ]
    else:
        faults = [
            FaultSpec("B2", {"domain": "shop.lab", "block_ip": lab.hosts["block_page"]}),
            FaultSpec("D4", {"delay_ms": 3000}),
            FaultSpec("N1", {"delay_ms": 2000, "jitter_ms": 500}),
        ]
    scenario.faults = faults
    diagnosis = {"round_id": "test", "model": "test", "method": "C", "findings": [], "trace": []}
    record = Referee(lab, ReplayDiagnoser([diagnosis]), lab.lab_info).run_round(scenario)
    assert record["status"] == "scored", record["lab_log"]
    assert record["reset_verified"]
    assert next(step for step in record["lab_log"] if step["step"] == "verify_symptom")["ok"]


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
def test_referee_runs_real_lab_with_replayed_diagnosis():
    fixtures = ROOT / "fixtures" / "first_integration"
    scenario = Scenario.from_dict(read_json(fixtures / "r2_tcp_refused.scenario.json"))
    replay = ReplayDiagnoser([read_json(fixtures / "r2_tcp_refused.diagnosis.json")])
    referee = Referee(DockerLab(), replay, LabInfo.load(ROOT / "config" / "lab.json"))
    record = referee.run_round(scenario)
    assert record["status"] == "scored", record["lab_log"]
    assert record["reset_verified"]
    assert next(step for step in record["lab_log"] if step["step"] == "verify_symptom")["ok"]


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
def test_capture_timeout_stops_remote_process(monkeypatch):
    lab = DockerLab()
    original = lab._run

    def run(service, *args, **kwargs):
        if args[:2] == ("sh", "-c") and "setsid" in args[2]:
            kwargs["timeout"] = 1
        return original(service, *args, **kwargs)

    monkeypatch.setattr(lab, "_run", run)
    result, _ = lab._capture("http://shop.lab/")
    assert result["exit_code"] is None
    assert result["cleanup"]["exit_code"] == 0
    assert original("client", "sh", "-c", "[ ! -f /tmp/netrunner-capture.pid ]")["exit_code"] == 0
    processes = original("client", "ps", "-o", "comm")
    assert processes["exit_code"] == 0 and "tcpdump" not in processes["stdout"].split()
    assert lab.reset().ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
def test_partial_injection_failure_is_recovered(monkeypatch):
    lab = DockerLab()
    original = lab._run

    def run(service, *args, **kwargs):
        result = original(service, *args, **kwargs)
        if service == "web" and args[:2] == ("iptables", "-A"):
            assert result["exit_code"] == 0
            result["exit_code"] = 1  # 실제 주입 후 명령 실패가 보고되는 상황.
        return result

    monkeypatch.setattr(lab, "_run", run)
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r2_tcp_refused.scenario.json")
    )
    record = Referee(lab, ReplayDiagnoser([]), LabInfo.load(ROOT / "config/lab.json")).run_round(
        scenario
    )
    assert record["status"] == "invalid" and record["reset_verified"]
    assert lab.health_check(scenario.target_url).ok


@pytest.mark.skipif(os.environ.get("NETRUNNER_INTEGRATION") != "1", reason="Docker 실험망 필요")
def test_real_lab_d2_alt_dns_refuses_connection_and_recovers():
    lab = DockerLab()
    scenario = Scenario.from_dict(
        read_json(ROOT / "fixtures/first_integration/r1_dns_old_ip.scenario.json")
    )
    scenario.faults[0].params["ip"] = lab.hosts["alt_dns"]
    try:
        assert lab.health_check(scenario.target_url).ok
        assert lab.inject(scenario.faults[0]).ok
        result = lab.verify_symptom(scenario)
        assert result.ok, result.observations
        assert "Connection refused" in result.observations["curl"]["stderr"]
        assert "Flags [R" in result.observations["capture"]["stdout"]
    finally:
        assert lab.reset().ok
        assert lab.health_check(scenario.target_url).ok
