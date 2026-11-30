"""반복 측정의 시나리오 단위 지표: pass@1, pass@k, pass^k.

같은 시나리오를 방식마다 여러 번 돌린 기록에서, 한 라운드의 성공을
"관측 가능한 장애의 원인을 모두 맞힘"으로 보고 시나리오마다 n번 중 c번
성공한 것을 센다. 진단 실패 라운드는 실패로 세고, 실험망 쪽 무효
라운드는 시도로 세지 않는다(report.py의 정확도 분모와 같은 기준).

- pass@1: 시나리오별 성공률 c/n의 평균. 한 번 답했을 때의 기대 성공률.
- pass@k: n번 중 k번을 뽑았을 때 한 번이라도 성공할 확률의 평균.
  진단기는 답을 하나만 내므로 실제로 얻는 성능이 아니라 상한이다.
- pass^k: k번을 뽑았을 때 모두 성공할 확률의 평균. 일관성을 본다.

n이 k보다 작은 시나리오는 k번을 뽑을 수 없어 pass@k와 pass^k에서
뺀다(제외한 수를 `short`에 적는다).
"""

from __future__ import annotations

from collections import defaultdict
from math import comb

from .contracts import Status
from .report import diagnosis_failed


def round_passed(rec: dict) -> bool | None:
    """라운드 성공 여부. 시도로 세지 않는 라운드는 None."""
    if rec["status"] == Status.SCORED:
        sc = rec["score"]
        return sc["scored_faults"] > 0 and sc["cause_correct"] == sc["scored_faults"]
    if diagnosis_failed(rec):
        return False
    return None


def pass_at(n: int, c: int, k: int) -> float:
    """n번 중 c번 성공일 때 k번을 뽑아 한 번이라도 성공할 확률."""
    return 1 - comb(n - c, k) / comb(n, k)


def pass_hat(n: int, c: int, k: int) -> float:
    """n번 중 c번 성공일 때 k번을 뽑아 모두 성공할 확률."""
    return comb(c, k) / comb(n, k)


def pass_k_rows(records: list[dict], k: int = 3) -> list[dict]:
    """모델·방식·세트별 pass@1, pass@k, pass^k."""
    attempts: dict[tuple, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        passed = round_passed(r)
        if passed is not None:
            attempts[(r["model"], r["method"], r["origin"])][r["scenario_id"]].append(passed)

    rows = []
    for (model, method, origin), by_scenario in sorted(attempts.items()):
        counts = [(len(v), sum(v)) for v in by_scenario.values()]
        full = [(n, c) for n, c in counts if n >= k]
        rows.append(
            {
                "model": model,
                "method": method,
                "origin": origin,
                "k": k,
                "scenarios": len(counts),
                "short": len(counts) - len(full),
                "pass1": sum(c / n for n, c in counts) / len(counts),
                "pass_at_k": sum(pass_at(n, c, k) for n, c in full) / len(full) if full else None,
                "pass_hat_k": sum(pass_hat(n, c, k) for n, c in full) / len(full)
                if full
                else None,
            }
        )
    return rows


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def format_pass_k(rows: list[dict]) -> str:
    """pass@k 행을 고정폭 텍스트 표로 바꾼다."""
    if not rows:
        return ""
    k = rows[0]["k"]
    header = f"모델 | 방식 | 세트 | 시나리오 | pass@1 | pass@{k}(상한) | pass^{k}(일관성) | 제외"
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append(
            f"{r['model']} | {r['method']} | {r['origin']} | {r['scenarios']} | "
            f"{_pct(r['pass1'])} | {_pct(r['pass_at_k'])} | {_pct(r['pass_hat_k'])} | {r['short']}"
        )
    return "\n".join(lines)
