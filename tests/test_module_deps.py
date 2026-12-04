"""모듈 사이 공통 값과 예외가 한 곳에서 정의되는지 확인한다(#137)."""

import ast
from pathlib import Path

from netrunner import breaker, completion, diagnoser, rule_diagnoser, tools
from netrunner.validate import LabInfo

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "netrunner"
LAB = LabInfo.load(ROOT / "config" / "lab.json")


def _imported_modules(name: str) -> set[str]:
    tree = ast.parse((PKG / f"{name}.py").read_text(encoding="utf-8"))
    return {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}


def test_completion_error_lives_in_its_own_module():
    assert breaker.CompletionError is completion.CompletionError
    # Diagnoser 쪽과 GLM 호출 모듈은 Breaker 모듈에 기대지 않는다.
    for name in ("diagnoser", "glm_baseline", "glm_client"):
        assert "breaker" not in _imported_modules(name), name


def test_large_ping_size_has_one_source():
    assert tools.MAX_PING_SIZE == 1472
    assert rule_diagnoser.BIG_PING_SIZE == tools.MAX_PING_SIZE
    ping = {"host": "shop.lab", "size": tools.MAX_PING_SIZE}
    assert tools.check_args("ping", ping, LAB) is None
    assert tools.check_args("ping", {**ping, "size": tools.MAX_PING_SIZE + 1}, LAB)
    for name in ("diagnoser", "rule_diagnoser"):
        assert "1472" not in (PKG / f"{name}.py").read_text(encoding="utf-8"), name
    assert diagnoser.GlmDiagnoser  # 모듈이 그대로 읽힌다
