# main 신규 변경(#125 정상값 전달, #127 Diagnoser) 검토

후보 48개 중 실재 36개, 반박 12개.


## 실재로 확인된 후보

### [high/medium] N1 회귀 신호(1/1 -> 0/2)가 풀리지 않았고, 프롬프트에 관측->원인 연결이 빠짐

- 관점: diag
- 위치: netrunner/diagnoser.py:156-158, 171-177; 삭제된 N1 문장은 git show 369e7e2:netrunner/diagnoser.py의 'HTTP 200이어도 해당한다' 문장

#119 댓글(이현섭, 12/01 03:41)은 수정 후 N1이 1/1에서 0/2로 떨어졌고, 두 번 다 약 100ms RTT가 관측됐지만 모델이 원인을 내지 않았다고 적는다. 프롬프트 변경이 여러 개라 원인을 나누지 못했다고도 한다. 기존 힌트는 '정상 RTT보다 일관되게 크게 늘면 경로/지연의 근거다'라는 관측->원인 연결이었다. 새 문장은 '차이를 원인 판단의 근거로 쓴다'로 일반화되면서 어느 단계 원인으로 이어지는지가 빠졌다. N1 전용 문장을 되살리지 않고도 연결을 주는 중립 문장이 가능하다(예: 정상값보다 크게 늘어난 관측은 그 관측이 가리키는 단계의 원인 목록에서 고른다). 2번 재측정 전에 N1·N3·D4 소규모 A/B로 확인하는 것을 권한다. 표본이 2건이라 확신은 중간이다.

**검증**: 후보 사실관계는 맞다. 신뢰도는 텍스트 확인 높음, N1 회귀의 원인 귀속 중간(표본 2건, 변경 여러 개).

1. 삭제된 N1 문장 확인: git show 369e7e2:netrunner/diagnoser.py 166-167행의 "이 실험망의 정상 왕복 시간은 약 1ms다 ... 경로 / 지연의 근거다. HTTP 200이어도 해당한다." 현재 파일 156-158행의 "같은 항목의 관측값이 정상값과 크게 다르면, 그 차이를 원인 판단의 근거로 쓴다"에는 단계·원인 이름이 없다. 허용 목록(_FAULT_LABELS, 28행)에는 DNS / 지연, 경로 / 지연, 경로 / 큐잉 지연이 함께 있어 RTT 증가를 어느 원인으로 이을지 모델이 정할 근거가 약하다.

2. 후보가 놓친 삭제: 같은 편집에서 "HTTP가 성공해도 느리다면 단계별 시간을 보고, 경로 지연이 의심되면 사용 가능한 ping으로 왕복 시간을 확인해 인용한다"(369e7e2 164-165행)도 빠졌다. 현재 175행은 "응답 여부와 왕복 시간은 ping으로 확인하고"만 남아 있어 지연 의심에서 ping으로 가는 연결이 없다. N1 전용 문장이 아니라 일반 지시가 빠진 것이다.

3. 회귀 근거: gh api로 확인한 #119 댓글(2026-12-01T03:41:55Z)은 N1 1/1에서 최종 0/2, 두 번 모두 약 100ms RTT 관측, 프롬프트 변경이 여러 개라 분리 불가라고 적는다. docs/status-2026-12-01.md 15행은 "N1 전용 힌트 빼기"를 계획 항목으로 적는다. 제거 자체는 의도였고, 그 뒤 연결 문장이 빠진 것이 문제다.

4. 수정 시 주의: tests/test_glm_diagnoser.py 453행은 옛 "정상 왕복 시간은 약 1ms" 부재를, 129행은 "그 차이를 원인 판단의 근거로 쓴다" 문구를 검사한다. 중립 문장을 넣을 때 129행 문구는 유지해야 한다. N1·N3·D4 A/B는 측정 대상인 고정 세트와 같은 장애라서 통과해도 일반화 증거가 되지 않는다. 또 정상값 ping_ms는 normal_reading.py의 5회 평균 대상 IP인데 진단 쪽 ping은 호스트명, 기본 4회(tools.py 150행)라 "같은 항목" 대응도 프롬프트에 명시되지 않았다.

파일은 수정하지 않았다.

### [medium/medium] 진단기 예외 원문이 Breaker 피드백과 프롬프트까지 간다(기존 경로, 이번 diff가 그대로 둠)

- 관점: leak
- 위치: /home/tori/project/NetRunner/netrunner/referee.py:160, /home/tori/project/NetRunner/netrunner/referee.py:274-290 (feedback_for), /home/tori/project/NetRunner/netrunner/breaker_prompt.py:84-99, /home/tori/project/NetRunner/netrunner/glm_client.py:74, /home/tori/project/NetRunner/netrunner/glm_client.py:112-121, /home/tori/project/NetRunner/netrunner/diagnoser.py:190-192 (glm_baseline.py 동일 구조)

CompletionError 메시지는 opencode 종료 코드와 stderr 최대 300자, 또는 모델 오류 이벤트 원문을 담는다. 이 문자열은 referee.py:160의 except Exception 분기를 거쳐 invalid_reason이 된다. feedback_for는 이를 BreakerFeedback에 그대로 넣고, breaker_prompt.py는 200자까지 프롬프트에 인용한다. 같은 원칙('모델 응답이나 API 오류 원문은 공유 결과에 기록하지 않는다', referee.py:245)은 PROPOSAL_FAILED에만 적용되고 진단기 쪽에는 적용되지 않았다. 이번 diff의 'except CompletionError: record; raise'는 이 경로를 그대로 둔다. 정답이 들어갈 가능성은 낮지만, Breaker가 진단기 쪽 원문을 받는다는 점에서 'Breaker는 BreakerFeedback만 받는다'는 경계에 어긋난다. 이 경로는 이번 diff가 만든 것이 아니다. stderr 실제 내용은 확인하지 못했다.

**검증**: 기계적 경로와 기존 여부는 확인됨(confidence high). 진단기 CompletionError는 diagnoser.py:190-192에서 다시 던져지고, referee.py:160 except Exception이 invalid_reason을 "진단 실행 오류: CompletionError: ..."로 만든다. feedback_for(referee.py:274-290)는 status INVALID인 Breaker 라운드를 BreakerFeedback으로 넘기고, breaker_prompt.py:90이 quote_one_line(MAX_REASON_LEN=200)으로 잘라 185행 프롬프트에 넣는다. 이 except 분기는 369e7e2 referee.py:152-153에도 있어 이번 diff가 만든 것이 아니다. 같은 문자열은 report.py:83·360·377에서도 쓰이고, 공개 측정 기록(artifacts/benchmark-runs/2026-11-24/rerun/rounds.jsonl, original/rounds-fixed-set-docker.jsonl, docs/benchmark-results-2026-11-24.md)에 "opencode 시간 초과(120초)", "모델 응답이 비어 있음"이 그대로 남아 있다. referee.py:245의 원칙은 PROPOSAL_FAILED에만 적용되어 있어 일관성 불일치는 맞다.
반박할 부분: 'BreakerFeedback만 받는다'는 CLAUDE.md 규칙은 문자 그대로 지켜진다. 채널은 BreakerFeedback 하나이고 과거 진단 파일이나 다른 매치 기록은 열지 않는다. 따라서 "경계에 어긋난다"는 표현은 오독이다. 진단기에는 RoundBrief(정답·scenario_id 제외)만 넘어가므로 정답 누출 가능성은 낮다. 심각도는 낮은 위생·일관성 문제로 보는 것이 맞다. stderr 원문 내용은 확인하지 못했다(공개 표본에서는 stderr 문구가 보이지 않음, 기록 파일은 열지 않음, confidence low).

### [medium/high] 정상값을 모든 방식이 같은 값이라 하지만 라운드마다 새로 잰다

- 관점: referee
- 위치: netrunner/referee.py:129 (run_round마다 _normal_reading 호출), netrunner/__main__.py run_method_rounds, netrunner/normal_reading.py:4, netrunner/contracts.py:140, CLAUDE.md:63, docs/interfaces.md:87

run_method_rounds는 반복 → 시나리오 → 진단기 순서로 run_round를 부르고, 각 run_round가 정상값을 다시 잰다. 같은 (반복, 시나리오)라도 방식마다 다른 시각에 잰 값을 받으므로 '다섯 방식이 같은 값을 받는다'는 문서 주장과 다르다. 비용도 방식 수만큼 곱해진다. 상태 문서 기준 고정 세트 450라운드(방식 5개)는 약 5시간이고, 라운드당 측정은 ping 5회와 docker exec 4회 때문에 대략 6~10초(추정)라 약 1시간을 더한다. (반복, 시나리오)마다 한 번만 재서 방식끼리 공유하면 측정이 90회로 줄고 문서와도 맞는다. 둘 중 하나를 골라 코드나 문서를 맞춘다.

**검증**: 실제 불일치다(confidence=high). 문서·계약은 다섯 방식이 같은 정상값을 받는다고 쓴다: CLAUDE.md:63("다섯 방식이 같은 값을 받는다"), docs/interfaces.md:87("다섯 방식이 모두 같은 값을 받아"), netrunner/contracts.py:140("모든 방식이 같은 값을 받아"), netrunner/normal_reading.py:4("같은 값으로 넘어간다"). 코드는 라운드마다 잰다. netrunner/__main__.py:162-166이 반복→시나리오→진단기 순서로 referee.run_round를 부르고, netrunner/referee.py:129이 run_round마다 _normal_reading(referee.py:195-204)을 호출해 measure_normal을 매번 실행한다. 캐시는 없다. 그래서 같은 (반복, 시나리오)라도 방식마다 다른 측정값이 들어간다. tests/test_normal_reading.py와 tests/test_methods.py:58은 라운드별 측정과 replay 비활성만 검사하고 방식 간 값 일치는 검사하지 않아, 이 불일치가 테스트로 잡히지 않는다. 비용 주장은 코드와 맞는다. 측정은 dig 2회, curl 1회, ping -c 5 1회(normal_reading.py:30-39, docker_lab.py run_probe)라 docker exec 4회이고, 450에서 90으로 줄면 측정이 360회 준다. 측정당 6~10초와 "약 1시간"은 추정이다(status-2026-12-01.md의 "약 5시간"은 라운드 기준). 수정 방향을 고를 때 주의할 점: (반복, 시나리오)당 한 번만 재서 공유하면 같은 묶음의 뒤쪽 방식은 방식당 라운드 시간만큼 앞서 잰 값을 받는다. 지금 방식은 각 라운드 직전 값을 받는다. 어느 쪽이든 문서 4곳(CLAUDE.md:63, docs/interfaces.md:87, contracts.py:140, normal_reading.py:4)을 함께 맞춰야 한다. 정답·기록 파일은 읽지 않았다.

### [medium/high] 정상값 측정 실패와 검사 거부가 기록에 남지 않는다

- 관점: referee
- 위치: netrunner/referee.py:195-205 (특히 202-203행 except Exception: return None), netrunner/toolbox.py:126-129 (_reject), netrunner/rule_diagnoser.py:267

_normal_reading은 예외를 None으로 삼키고, 측정용 Toolbox의 거부 기록은 tools.close() 뒤 버려진다. 그래서 brief.normal이 None이면 측정을 끈 경우와 측정했지만 실패한 경우를 기록으로 구분할 수 없다. 예를 들어 ping이 계속 거부되면 ping_ms가 모든 라운드에서 None이 되고, rule_diagnoser.py:267은 normal.ping_ms or 0으로 0ms 기준을 써서 조용히 절대 임계값 판정으로 바뀐다. 실험 결과 해석이 달라지는데 흔적이 없다. 측정 상태와 거부 목록을 rec(예: normal_probes, normal_rejected)에 남기는 것을 권한다.

**검증**: 확신 high. 핵심 주장은 코드로 확인된다. (1) referee.py:202-203의 except Exception: return None이 측정 예외를 값 없이 삼키고, _normal_reading(195-205)은 step이나 lab_log에 아무것도 남기지 않는다. (2) _normal_reading은 측정용 Toolbox의 probes()와 rejected_calls()를 한 번도 읽지 않는다. rejected_calls()를 읽는 곳은 referee.py:166(진단기 창구)뿐이라 toolbox.py:126-129의 거부 기록은 기록에 도달하지 않는다. 다만 "tools.close() 뒤 버려진다"는 표현은 부정확하다. close()가 지우는 것은 없고 읽는 코드가 없을 뿐이다. (3) brief.normal이 None이면 rule_diagnoser.py:128이 NormalReading()으로 바꾸고, 267행(ping_ms or 0)과 212행(lookup_ms or 0)이 0ms 기준을 쓴다. 이 대체는 rule_diagnoser.py:49 주석과 tests/test_normal_reading.py:157-158에 의도된 동작으로 적혀 있어 숨은 오류는 아니다. 문제는 기록에 흔적이 없다는 점이다. 과장된 부분: "흔적이 없다"와 "구분할 수 없다"는 부분적으로만 맞다. ping_ms만 null이면 rec["brief"]["normal"]에 null로 남고(referee.py:142, 148-150), 측정 끔과 실패는 probe_runner 키(referee.py:87)와 조합하면 진입점 기준으로 추론된다. 다만 명시 기록은 없고, 실패 원인(거부, RTT 줄 없음, 예외)은 전부 빠진다. docs/interfaces.md:87도 재지 못한 값과 재생 모드의 끔을 같은 null로 적고 있다. 예시의 "ping 계속 거부"는 설정상 가능성이 낮다. config/lab.json:16에서 ping은 활성이고 인자(count 5)도 tools.py 범위 안이라, 거부는 실험망 실행 실패(ok=False)에서만 생긴다. 이 부분은 실행으로 확인하지 못했다. 같은 부류의 누락으로 _baseline_curl_error(referee.py:58-75)의 입력 창구 기록과, 성공한 정상 측정 검사의 출력(normal_reading.py 전체)도 어디에도 남지 않는다. 권고(normal_probes, normal_rejected, 측정 상태 키)는 타당하다.

### [medium/high] 정상값이 방식별 라운드마다 따로 측정돼 '모든 방식이 같은 값'이라는 설계·문서와 어긋남

- 관점: diag
- 위치: netrunner/__main__.py:162-166, netrunner/referee.py:129, netrunner/normal_reading.py:3-4, netrunner/contracts.py NormalReading 독스트링, docs/interfaces.md 3절 normal 문단

run_method_rounds가 시나리오마다 진단기별로 referee.run_round를 따로 부르고, run_round는 주입 전마다 _normal_reading으로 새로 잰다. 같은 시나리오의 다섯 방식 라운드가 서로 다른 정상값을 받는다. 그런데 normal_reading.py, contracts.py, interfaces.md와 #119 결정 댓글(김세중, 12/01)은 '모든 방식이 같은 값을 받는다'고 적는다. 라운드 직전 측정은 상태 변화에 더 가깝게 맞아 설계로는 나을 수 있다. 하지만 결과 문서의 측정 조건에 그대로 옮기면 틀린 문장이 된다. 문서를 라운드별 측정으로 고치거나, 시나리오당 한 번 재서 공유하도록 바꾸고 테스트로 고정한다. 후자는 정상 측정을 450회에서 90회로 줄인다.

**검증**: 후보는 실제 불일치다(confidence: high). 파일을 직접 열어 확인했다.

- 코드는 라운드마다 잰다. netrunner/__main__.py:162-166이 반복→시나리오→진단기 순서로 referee.run_round를 부른다. referee.py:129은 run_round 안에서 주입 전마다 _normal_reading을 호출하고, 그 함수(referee.py:195-203)는 measure_normal로 매번 새로 잰다. 같은 시나리오의 다섯 방식 라운드는 각자 따로 잰 값을 받으며, 같은 값이 된다는 보장이 없다.
- 설계 문서와 주석은 "같은 값"이라고 적는다. netrunner/normal_reading.py:3-4("모든 진단 방식에 같은 값으로 넘어간다"), netrunner/contracts.py:140-141(NormalReading 독스트링), docs/interfaces.md:87("다섯 방식이 모두 같은 값을 받아"). 후보가 빼먹은 위치도 있다: CLAUDE.md:63("다섯 방식이 같은 값을 받는다", 702b768이 추가). #119 댓글 김세중 2026-12-01T04:31:05Z도 "다섯 방식 모두 같은 값을 받고"라고 적었고, 같은 댓글에서 "진단기가 따로 재면 방식마다 조건이 달라진다"고 경고했다. 코드가 정확히 그 경우다.
- 이 공유를 고정하는 테스트는 없다. tests/test_normal_reading.py:103-131은 라운드 하나만 보고, tests/test_methods.py:64-70은 measure_normal 플래그 전달만 본다.
- 후보의 수치는 맞다. 고정 세트 30×방식 5×3회=450이고, 시나리오·반복마다 한 번 재서 공유하면 90회다. 반복 사이까지 공유하면 30회다. 이것은 수정 방식의 선택 문제이고, 결함 주장 자체를 바꾸지 않는다.
- 파일 수정은 하지 않았고 정답·기록 파일도 읽지 않았다.

### [medium/high] 합의 목록 밖의 프롬프트 변경이 섞여 before/after 비교에서 정상값 효과를 분리할 수 없음

- 관점: diag
- 위치: netrunner/diagnoser.py:231-239 (빈 결론 후 재요청 문장), netrunner/diagnoser.py:175-176 (ping과 ping_large 비교 힌트)

합의 목록(status-2026-12-01 1번, #119 댓글)은 정상값 블록, N1 힌트 제거, 큰 ping 유지다. 빈 결론 후 재요청 문장은 '이미 관측한 결과만으로 진단을 마치지 말고 ... 아직 실행하지 않은 검사를 하나 골라'로 바뀌었다. 기본 프롬프트의 '확인할 수 없으면 findings:[]를 반환한다'와 충돌하고, 빈 결론이 한 번 나오면 추가 검사를 강제한다. '패킷 크기에 따른 차이를 보려면 ping과 ping_large를 비교'는 모든 라운드에 들어가는 MTU·큐잉 쪽 힌트다. HTTP 200 문장은 이현섭 댓글에 '안내 보완'으로 언급돼 제외했다. 두 변경은 합의 목록에 없다. 450라운드 재측정에 섞이면 결과 문서에서 정상값 효과만 따로 말할 수 없다. 별도 커밋으로 나누거나 결과 문서에 바뀐 프롬프트 목록을 함께 적는다.

**검증**: 대체로 사실이다. 다만 원인 설명 세 군데를 좁혀야 한다.

(1) 빈 결론 재요청 문장 변경은 사실이다. netrunner/diagnoser.py:233-238이 f822bfe에서 바뀌었다. 369e7e2의 215-216행은 "직전 결론에는 확인된 장애 원인이 없다 ... 하나 선택한다"였다. #119 댓글에서 이 문장을 합의한 기록은 없다. 김세중 04:31 댓글의 "빈 진단" 항목은 정상값 차이 문장으로 대응하자는 제안이다. 재요청 문구 자체는 언급이 없다.

(2) "강제한다"는 과장이다. 재요청 메커니즘(empty_retry_used, diagnoser.py:231-239)은 369e7e2에도 있었다. 바뀐 것은 "마치지 말고", "{"check":...}으로만 응답" 같은 문구 강도다. 재요청 뒤 두 번째 빈 결론은 그대로 받는다(diagnoser.py:240-241). 181행 "확인할 수 없으면 findings:[]"와의 충돌도 이전부터 있던 것이다.

(3) 175-176행 ping/ping_large 비교 문장은 사실이다. 조건 없이 모든 프롬프트에 들어가고 369e7e2에는 없었다. 합의된 것은 "큰 ping 메뉴 유지"(김세중 04:15)이고, 비교 문장은 합의에 없다. tests/test_glm_diagnoser.py:452가 이 문장을 고정한다. 그 테스트는 MTU 블랙홀 finding과 함께 쓰이므로 패킷 크기 차이 힌트는 특정 장애(MTU성)를 가리킨다. 04:15 설계의 "특정 장애를 가리키지 않는 문구"와 어긋난다. "큐잉" 언급은 본문에 근거가 없다.

(4) 재측정 교란은 맞다. 다만 원인은 합의된 묶음(정상값 블록, N1 힌트 제거, 큰 ping)에도 이미 있다. LhsD235가 12-01 03:41 댓글에서 "프롬프트 변경이 여러 가지라 N1 힌트 제거만의 영향인지는 판단하기 어렵다"고 적었다. 합의 밖 변경은 그 교란을 더할 뿐이다. 목록을 결과 문서에 적으면 교란은 남는다. 정상값 효과를 실제로 분리하려면 비교 문장과 재요청 문구를 되돌린 절제 실행이 필요하다. 별도 커밋만으로는 효과가 분리되지 않는다.

추가 항목 하나: diagnoser.py:158 "인용은 장애 상태에서 실행한 검사 결과를 사용한다"도 합의 목록에 없다. 정상값 블록에 붙은 작은 문장이다.

재측정은 아직 시작되지 않았다. 김세중 05:24 댓글에서 보류됐고, 7라운드 중단본은 결과에 쓰지 않는다고 적혀 있다. 그래서 지금 문구를 정리할 시점이 남아 있다. 정보 확인에는 gh api의 #119 댓글과 git diff 369e7e2 HEAD만 사용했고, ~/netrunner-private는 읽지 않았다.

### [medium/medium] GLM의 ping 관측은 호스트 이름, 정상 ping은 DNS 주소로 재서 같은 항목이 아님

- 관점: diag
- 위치: netrunner/diagnoser.py:120-121 (ping, ping_large가 host 이름 사용), netrunner/normal_reading.py:36-39 (정상 ping은 path_host IP), netrunner/docker_lab.py:76-79 (ping 인자를 그대로 전달)

정상 ping은 보조 DNS가 알려 준 IP로 5회 잰다. GLM의 ping과 ping_large는 호스트 이름을 넘기므로 실험망 클라이언트의 리졸버가 이름을 풀어 쓴다. DNS 장애 라운드에서는 이름이 다른 주소로 풀려 대상이 달라진다. 그런데 프롬프트는 '같은 항목의 관측값이 정상값과 크게 다르면' 근거로 쓰라고 한다. 또 ping_large(1472바이트)에 대응하는 정상값이 NormalReading에 없어서(ping_ms는 작은 ping 평균) 큰 ping을 작은 ping 기준과 비교하게 된다. 해결: GLM의 ping도 같은 IP를 쓰거나, 정상값에 ping_large_ms를 더하거나, 프롬프트에 '정상값이 없는 항목은 비교하지 않는다'를 넣는다. 이 실험망은 지연이 작아 영향이 제한적일 수 있다.

**검증**: 실제 불일치로 확인했다. 반박 근거는 찾지 못했다.

확인한 사실:
1. 측정 방식이 다르다. diagnoser.py:120-121은 ping과 ping_large에 호스트 이름(host)을 넘긴다. 정상값은 normal_reading.py:37-39에서 보조 DNS 답의 IP(없으면 기본 DNS 답, 그다음 이름)로 5회 잰다. 방식 A(rule_diagnoser.py:123, _path_host 139-145)는 정상값과 같은 IP를 쓴다. GLM만 다르다.
2. 이름은 클라이언트의 리졸버(compose.yaml:27 `dns: 10.20.0.53`, 기본 DNS)로 풀린다. 기본 DNS 장애(D2 잘못된 IP, docker_lab.py:589-603. B2 차단 안내 IP, docker_lab.py:551-556)는 기본 DNS에서만 주소를 바꾸고(_set_dns, docker_lab.py:295), 보조 DNS는 건드리지 않는다. 따라서 이 두 라운드에서 GLM의 ping은 정상값과 다른 주소를 잰다. D1(이름 없음, faults.py D1 정의)은 다른 주소가 아니라 이름 확인 실패로 나타난다. 본문의 "다른 주소로 풀려"는 D2·B2에는 맞고 D1에는 "실패"가 더 정확하다.
3. 정상 상태에서는 두 경로가 같은 웹 IP(10.20.0.10)로 가므로 일반 라운드에는 차이가 없다. 영향은 기본 DNS 계층 장애 라운드에 한정된다.
4. ping_large에는 대응 정상값이 없다. NormalReading(contracts.py:145-150)에는 ping_ms만 있고, measure_normal은 크기 없는 ping 한 번만 잰다(normal_reading.py:39). 프롬프트 diagnoser.py:157은 "같은 항목"만 말하고 정상값이 없는 항목을 어떻게 할지 정하지 않는다. 175-176행은 ping과 ping_large를 서로 비교하라고 해서 ping_large를 ping_ms와 대조할 여지가 있다. 오독 빈도는 불확실하다(confidence 중간). 방식 A도 큰 ping 평균을 normal.ping_ms와 비교하므로(rule_diagnoser.py:267) 같은 문제의 선례가 있다.
5. 본문 "보조 DNS가 알려 준 IP"는 정확히는 보조 DNS → 기본 DNS → 이름 순 fallback이다(normal_reading.py:37-38). 사소한 부정확이다.

해결안 평가: GLM ping을 IP로 바꾸는 것은 한 줄 수정이 아니다. checks는 루프 전에 이름으로 만들어지고(diagnoser.py:120-121), 진단기는 DNS 답을 미리 모른다. 테스트도 이름을 고정한다(tests/test_glm_diagnoser.py:314). 반면 실험망 N1 검사는 DNS와 무관하게 고정 웹 IP ping을 쓴다(docker_lab.py:1243-1244), 방식 A도 IP를 쓰므로 방향은 설계와 맞다.

확인하지 못한 것(confidence low): "지연이 작아 영향이 제한적"이라는 판단은 이 파일들로는 검증할 수 없다. D2에서는 RTT 차이보다 다른 주소의 무응답을 근거로 쓰는 쪽으로 영향이 나타날 수 있다(추측).

### [medium/high] 정상값 측정 실패가 기록에 남지 않아 None이 실패인지 미측정인지 구분되지 않음

- 관점: diag
- 위치: netrunner/referee.py:195-205 (except Exception 후 None 반환), netrunner/normal_reading.py:22-24와 referee.py:204-205 (정상 창구의 거부·검사 기록 폐기)

_normal_reading은 모든 예외를 삼키고 None을 돌려준다. 정상 측정 창구의 rejected_calls와 probes는 tools.close() 뒤 읽히지 않고 버려진다. 라운드 기록에는 정상 측정 실패의 흔적이 없다. 예를 들어 ping 인자가 거부되면 ping_ms만 None이 되고 이유가 기록에 없다. 2번 재측정(약 10시간)이 이 값에 기대므로 체계적 실패가 나와도 조용히 전부 None이 될 수 있다. 해결: 라운드 기록에 정상 측정의 검사 출력 요약, 거부 사유, 측정 오류 문구를 따로 남긴다(brief에는 넘기지 않는다).

**검증**: 실재하는 결함이다(확신 높음). 다만 '흔적이 없다'와 '거부 예시'는 과장이라 정정이 필요하다.

확인한 사실:
1. referee.py:202-203 `except Exception: return None`에는 기록이 없다. 정상 측정은 step()을 거치지 않아 lab_log에도 남지 않는다(referee.py:199-205).
2. normal_reading.py:22-24 `_output`은 probe_id가 없는 거부 응답을 None으로 바꾸면서 view.error(거부 사유)를 버린다. toolbox.py의 `_reject`가 만든 사유가 여기서 사라진다.
3. 정상 창구의 probes()와 rejected_calls()는 referee.py:204-205의 close() 뒤 어디서도 읽히지 않는다. rec["probes"]와 rec["rejected_calls"]는 진단기 창구(referee.py:165-166)에서만 채워진다.

정정이 필요한 부분:
- 기록에 흔적이 전혀 없지는 않다. referee.py:152 `rec["brief"] = asdict(brief)`에 normal의 null 필드가 남는다. 빠진 것은 null의 이유, 예외, 거부 사유, 원문 출력이다.
- '실패와 미측정 구분 불가'는 명시 키가 없다는 뜻으로는 맞다. 다만 referee.py:87 probe_runner로 간접 추정은 된다. 진입점에서는 measure_normal과 runner가 같이 켜지므로(__main__.py:202, 451) 실제로는 추정이 가능하다.
- 예시 '인자 거부'는 현재 값으로는 재현되지 않는다. NORMAL_PING_COUNT=5는 count 범위 1~10 안이다(tools.py `_int_between(1, 10)`). ping host는 DNS 응답 IP가 10.20.0.0/24 안이어야 통과한다(config/lab.json). 실제로 None을 만드는 더 현실적 경로는 ping 전량 손실이다. docker_lab.py:81이 exit 1을 정상으로 받아 read_ping이 avg None을 돌려주며, 이는 거부와 같은 None이라 구분되지 않는다(tests/test_normal_reading.py의 missing_values 테스트가 이 None을 의도한 값으로 본다).
- 예외 경로는 좁다. 실험망 예외는 toolbox.py `call`의 try/except가 이미 거부로 바꾼다. 남는 것은 해석 코드의 버그뿐이다.

제안 방향(요약과 사유를 별도 키로, brief에는 넣지 않음)은 타당하다. 기존 단언 record["probes"] == []와도 충돌하지 않는다. 제목의 '흔적 없음'은 '사유와 원문 흔적 없음'으로 고쳐 쓰기를 권한다. 심각도는 중간이다. 채점에는 영향이 없고 2번 재측정 결과의 해석 가능성에 영향이 있다.

### [medium/high] 정상값 측정 실패가 기록에 남지 않음

- 관점: tests
- 위치: netrunner/referee.py:195-206 (_normal_reading), netrunner/toolbox.py:86-100 (call)

_normal_reading은 임시 Toolbox의 probes()와 rejected_calls()를 버리고, 예외가 나면 return None으로 삼킨다. 그런데 Toolbox.call이 실험망 예외를 이미 거부 기록으로 바꾸므로, 실험망 오류는 예외로 올라오지 않고 해당 값만 None이 된다. 결과적으로 정상값이 빠진 라운드가 '측정 안 함'과 구분되지 않는다. CLAUDE.md의 '실험망 함수가 예외를 내도 실패로 기록한다' 원칙과 어긋나며, 테스트에도 이 경로가 없다. 제안: 정상 측정의 probes와 rejected_calls를 라운드 기록에 남기고, runner가 예외를 던지는 경우의 테스트를 추가한다.

**검증**: real=true. 인용한 사실은 파일에서 모두 확인했다. referee.py:199-205의 _normal_reading은 임시 Toolbox의 probes()와 rejected_calls()를 기록하지 않고 닫으며, 202-203행은 Exception을 잡아 None을 돌려준다. toolbox.py:91-94가 실험망 예외를 거부 기록으로 바꾸므로 실험망 오류는 해당 필드의 null로만 남는다. 검사 기록 키(probes, rejected_calls)는 진단기 경로에만 쓰인다(referee.py:165-166). 테스트는 Toolbox 단위의 예외→거부만 본다(tests/test_toolbox.py:94-103). tests/test_normal_reading.py에는 실험망 예외나 except 분기를 치는 테스트가 없다.

다만 '측정 안 함과 구분되지 않는다'는 과장이다. 측정이 돌면 rec["brief"](referee.py:152)에 필드별 null이 남으므로 전체 null(측정 안 함)과는 구분된다. 구분되지 않는 것은 except 분기의 전체 null과, 필드 null의 원인(실험망 오류 대 응답 없음)이다. 영향은 rule_diagnoser.py:49, 128에서 null을 0ms로 보고 절대 기준으로 떨어지므로 방식 A 판정이 원인 기록 없이 바뀐다는 점이다. 제안의 '검사 기록을 남기자'는 rec["probes"]에 넣으면 test_normal_reading.py:124(record["probes"] == [])와 docs/interfaces.md 3절("진단기의 검사 기록과 한도에 들어가지 않는다")과 충돌하므로 별도 키로 해야 한다. CLAUDE.md의 '실패로 기록' 원칙을 근거로 드는 부분은 해석 여지가 있다. 사실 확인의 확신도는 높고, 심각도는 중간으로 본다.

### [medium/high] llm_turns 키가 조건부로 추가되고 기록 문서에 없음

- 관점: tests
- 위치: netrunner/referee.py:167-168, netrunner/referee.py:65-70 (_new_record), docs/interfaces.md:188, netrunner/__init__.py:3

_new_record는 '모든 키를 처음부터 둔다'는 원칙을 주석과 docs/interfaces.md 6절('모든 키는 처음부터 있고')에 명시하는데, llm_turns는 값이 있을 때만 넣는다(if turns := ...). 방식 A나 실패 라운드의 기록에는 이 키가 없다. 6절에도 llm_turns 설명이 없다. SCHEMA_VERSION은 여전히 '0.1'이고, brief.normal과 llm_turns로 기록 모양이 바뀌었으므로 버전을 올릴지 판단이 필요하다. 제안: 기본값 []로 처음부터 두고 6절에 키를 추가한다.

**검증**: 확인됨(확신 높음). (1) netrunner/referee.py:65-70 _new_record는 주석(67-68)대로 모든 키를 처음에 두지만 llm_turns 키가 없다. (2) referee.py:166-168 `if turns := toolbox.llm_turns(): rec["llm_turns"] = turns`는 값이 있을 때만 키를 만든다. 이 대입은 f822bfe 이후 diff에서 새로 들어왔다. (3) 키가 빠지는 경우: 방식 A는 rule_diagnoser.py에서 record_llm_turn을 부르지 않아 빈 목록이고, 진단 전에 끝난 라운드(rejected, 정상 확인·주입 실패 등)는 이 대입이 진단 try/finally 안(referee.py:157-168)에만 있어 키가 없다. (4) docs/interfaces.md:188 "모든 키는 처음부터 있고, 값이 없으면 null이나 빈 목록이다"와 어긋난다. 6절(186-205)에는 llm_turns 설명이 없고, probe_runner(referee.py:76-77)도 docs에 없다. (5) 현재 소비자는 테스트뿐(tests/test_glm_diagnoser.py:92, 221-223)이라 실행 영향은 작다(low–medium). 키 존재를 검사하는 테스트는 없다. (6) 제안(기본값 []로 _new_record에 두고 finally에서 무조건 대입)은 proposal_failed 경로(referee.py:240)도 맞춘다. SCHEMA_VERSION은 netrunner/__init__.py:3에서 "0.1"이며 이번 diff에서 바뀌지 않았다. docs/interfaces.md에는 버전 올림 기준이 없다. brief.normal(contracts.py 추가분)과 llm_turns로 기록 모양이 바뀌었으므로 버전 판단은 정책 결정 사항이다. 이 부분은 real 판정과 무관하다.

### [medium/high] 정상값 경로 선택과 1472 상수가 여러 곳에 중복

- 관점: tests
- 위치: netrunner/normal_reading.py:36-38, netrunner/rule_diagnoser.py:139-145 (_path_host), netrunner/rule_diagnoser.py:56 (BIG_PING_SIZE), netrunner/diagnoser.py:121, netrunner/tools.py:81, 88, 151

measure_normal의 경로 주소 선택(알트 DNS, 기본 DNS, 이름 순)이 rule_diagnoser._path_host와 같은 규칙을 따로 적었다. probe_output.py로 해석 함수를 모은 취지와 맞지 않고, CLAUDE.md의 '같은 규칙이나 값을 두 곳에 적지 않는다'에 어긋난다. 1472도 BIG_PING_SIZE, diagnoser.py의 리터럴, tools.py의 허용 범위에 각각 있다. 제안: 경로 선택 함수를 한 곳(probe_output 등)에 두고, 크기 상수는 tools.py의 단일 출처에서 가져온다.

**검증**: 후보의 두 사실 주장은 코드에서 확인된다. 반박 근거가 없다.

(1) 경로 주소 선택 중복. netrunner/normal_reading.py:36-38은 alt, primary, 이름 순으로 주소를 고르고 min을 쓴다. netrunner/rule_diagnoser.py:139-145의 _path_host도 같은 순서와 같은 결과를 낸다(단락 평가 결과가 루프와 같다). 369e7e2에도 _path_host가 있었고, normal_reading.py:36의 주석 "방식 A와 같이"가 이를 따라 썼음을 밝힌다. 702b768 커밋 메시지는 해석 코드를 probe_output.py로 옮겨 A와 심판이 같이 쓴다고 했지만, 경로 선택 규칙은 옮기지 않았다. CLAUDE.md의 "같은 규칙이나 값을 두 곳에 적지 않는다"에 어긋난다.

(2) 1472 중복. netrunner/rule_diagnoser.py:56(BIG_PING_SIZE), netrunner/diagnoser.py:121(ping_large의 "size": 1472), netrunner/tools.py:81(size 허용 상한), tools.py:88(JSON 스키마 maximum), tools.py:151(설명 문구)에 각각 적혀 있다. 후보에 없던 diagnoser.py:163의 프롬프트 문구 "1472바이트"도 같은 값이다.

보정할 점: tools.py의 1472는 허용 상한이고 BIG_PING_SIZE는 측정 크기라 개념이 다르다. 그래서 단일 출처를 어디에 둘지는 설계 선택이다(예: tools.py가 상수를 내보내고 rule_diagnoser와 diagnoser가 가져다 쓰기). 제안한 "tools.py에서 가져오기"는 한 방법이다. 중복이 있다는 사실 자체는 맞다. 테스트 파일의 1472 리터럴은 검토 대상에서 뺐다.

### [medium/medium] Toolbox에 모델 응답 기록이 섞이고 Diagnoser가 쓸 수 있음; GlmDiagnoser.diagnose가 길어짐

- 관점: tests
- 위치: netrunner/toolbox.py:70-76 (record_llm_turn, llm_turns), netrunner/diagnoser.py:110-263 (GlmDiagnoser.diagnose)

Toolbox는 검사 창구인데 record_llm_turn과 llm_turns를 더해 모델 응답 요약까지 보관한다. 이 메서드는 Diagnoser가 받는 같은 객체의 공개 메서드라서, Diagnoser가 임의 항목을 라운드 기록에 넣을 수 있다. 채점에는 쓰이지 않지만 '채점은 창구 기록으로만' 원칙의 신뢰 경계가 약하다. 또 GlmDiagnoser.diagnose가 약 150행으로 길어져 프롬프트 문자열, 재시도 정책, 라벨 검사가 한 함수에 섞였다(SRP). 제안: 기록 장치를 별도 객체로 분리하고 프롬프트 생성을 함수로 뺀다.

**검증**: 후보의 사실 주장은 대부분 맞다. 다만 '채점 신뢰 경계 약화'라는 심각도는 과장이고, 실질 문제는 응집도와 길이(SRP)다.

(1) Toolbox 응집도: toolbox.py:70-76이 record_llm_turn과 llm_turns를 검사 창구에 추가했다. toolbox.py:1-6 docstring은 창구의 목적을 검사·한도·실제 출력 기록으로 적는데, 모델 턴 기록은 그 목적 밖이다. 호출처는 diagnoser.py:191,196,217,246과 glm_baseline.py:79,84,91이고, referee.py:167-168이 rec["llm_turns"]에 쓴다. diagnose(brief, tools)가 같은 Toolbox를 받으므로(referee.py:156, diagnoser.py:110) Diagnoser 코드가 임의 kwargs를 넣을 수 있다는 지적은 코드상 맞다.

(2) 채점 경계는 깨지지 않는다: score()는 probes만 읽는다(scoring.py:164, 170, 187). llm_turns는 netrunner/에서 scoring과 report가 읽지 않는다(grep). probes()와 llm_turns()는 사본을 돌려준다. 기록되는 값도 check는 offered 검증 뒤에만 들어가고(diagnoser.py:275), probe_id는 창구가 발급하며, findings는 표준 라벨로 치환된 뒤 기록되고(diagnoser.py:214-219), reason은 고정 문구다(diagnoser.py:272-289, glm_baseline.py:107-121). rec["diagnosis"]는 Diagnoser 반환값 그대로 기록되므로(referee.py:172) 기록 무결성은 이미 Diagnoser 코드에 맡겨져 있고, llm_turns가 새 신뢰 면을 열지는 않는다. '채점은 창구 기록으로만' 원칙 훼손이라는 표현은 근거가 약하다.

(3) GlmDiagnoser.diagnose 길이: 실제로 길다. diagnoser.py:110-262, 153행이다(기준 커밋 369e7e2에서는 109-241, 133행). 한 함수에 프롬프트 문자열(153-185), 재시도 정책 플래그 세 개(193-206, 222-230, 231-239), 표준 라벨 치환(213-216), 도구 호출과 캡처 요약(243-256)이 섞여 있다. CLAUDE.md의 단일 책임 기준에 어긋나므로 이 부분은 근거가 충분하다.

결론: 응집도와 길이 지적은 유효하다. 신뢰 경계 지적은 심각도를 낮춰 읽어야 한다.

### [medium/high] interfaces.md 4절과 6절이 새 필드를 반영하지 않음

- 관점: tests
- 위치: docs/interfaces.md:162 (4절 trace 설명), docs/interfaces.md:188 (6절)

4절은 trace를 '옛 형식과 호환하려고 남긴 칸'이라고만 적었다. 그런데 GLM 진단기가 이제 tools.probes()를 trace에 채우고(diagnoser.py:260), ReplayDiagnoser는 trace의 검사를 다시 실행한다. 그래서 기록에서 diagnosis.trace가 probes와 같은 내용으로 중복된다. 6절에는 llm_turns와 brief.normal에 대한 설명이 없다. 제안: 4절에 GLM의 trace 채움과 재생 동작을 적고, 6절에 llm_turns 키를 추가한다.

**검증**: 후보의 사실관계는 파일로 확인됨(confidence: high). docs/interfaces.md:162은 trace를 "옛 형식과 호환하려고 남긴 칸, 채점에 쓰지 않음"으로만 적었다. diagnoser.py:260은 GLM이 tools.probes()를 trace에 채우고, diagnoser.py:330-331은 ReplayDiagnoser가 trace 검사를 창구로 다시 실행한다. 6절(docs/interfaces.md:186-207)에는 llm_turns가 없고(docs 전체 grep 0건), brief.normal 설명도 없다(normal 설명은 3절 87행). 중복도 실제다. tests/test_glm_diagnoser.py:88이 diagnosis.trace == probes를 단정한다. 고칠 때 고려할 점은 세 가지다. (1) llm_turns는 referee.py:167-168에서 값이 있을 때만 넣고, _new_record(referee.py:68-89)의 초기 키에는 없다. 그런데 referee.py:67 주석과 docs/interfaces.md:188의 "모든 키는 처음부터 있고"와 어긋난다. 6절에 llm_turns를 추가할 때 "없을 수 있음"을 적거나 초기화를 고쳐야 한다. (2) trace는 채점에는 안 쓰지만 재생 입력이다. lab.py:114 ReplayRunner.from_diagnoses가 trace를 읽으므로 "옛 형식 호환용"이라는 설명은 부정확하다. (3) 중복은 GLM 라이브 라운드에만 생긴다. ReplayDiagnoser는 diagnoser.py:337에서 trace를 비우고, HttpDiagnoser(diagnoser.py:70)는 창구를 거치지 않아 중복되지 않는다. 심각도는 낮고 문서 정확성 문제다. 정답·기록 파일은 읽지 않았고, 파일은 수정하지 않았다.

### [low/high] 정상값을 방식마다 따로 재는데 '모든 방식이 같은 값'이라고 적혀 있다

- 관점: leak
- 위치: /home/tori/project/NetRunner/netrunner/normal_reading.py:4, /home/tori/project/NetRunner/CLAUDE.md (normal_reading.py 항목, '다섯 방식이 같은 값을 받는다'), /home/tori/project/NetRunner/docs/interfaces.md (3절 normal 문단), /home/tori/project/NetRunner/netrunner/__main__.py (run_method_rounds: 방식마다 referee.run_round 호출)

_normal_reading은 run_round마다 호출된다. run --diagnoser A --diagnoser C처럼 같은 시나리오를 방식별로 돌리면, 각 방식은 주입 전에 새로 잰 값을 받는다. 같은 시나리오라도 방식 사이에 입력 수치가 다르고, 측정이 실패해 None이 되는 라운드도 방식별로 따로 생긴다. 방식 편향이라기보다 측정 잡음에 가깝지만, 문서의 '같은 값을 받는다'는 사실과 다르다. 또 정상 측정의 ping 표본 수(NORMAL_PING_COUNT=5)가 방식 A의 작은 ping 표본 수(PING_COUNT=10)와 달라서 기준선과 관측의 잡음 수준이 다르다. 공정 비교를 주장하려면 시나리오 인스턴스당 한 번 재서 공유하거나, 문서 문구와 표본 수를 맞춰야 한다.

**검증**: confidence=high. 문서와 실제 동작이 다르다는 지적은 맞다.

근거: referee.py:93, 129, 195-205에서 run_round마다 _normal_reading이 measure_normal을 새로 부른다. __main__.py:164-166 run_method_rounds는 방식마다 referee.run_round를 호출한다. 그래서 같은 시나리오라도 방식마다 따로 잰 값을 받고, 측정 실패 None도 방식별로 생긴다. 그런데 같은 값이라는 문장이 네 곳에 있다: normal_reading.py:4, contracts.py:140-141("모든 방식이 같은 값을 받아"), CLAUDE.md:63("다섯 방식이 같은 값을 받는다"), docs/interfaces.md:87("다섯 방식이 모두 같은 값을 받아"). contracts.py는 제목에 없던 추가 위치다.

표본 수 지적도 맞다. normal_reading.py:19 NORMAL_PING_COUNT=5, rule_diagnoser.py:57 PING_COUNT=10, rule_diagnoser.py:123이 방식 A의 작은 ping에 쓴다. GLM 방식의 ping 횟수는 모델이 고르고 기본 4회다(tools.py:150). 그래서 표본 수가 맞는 대상은 A 하나가 아니라 측정값 자체와 GLM 기본값까지 여러 개다.

제목에 없던 추가 사항: rule_diagnoser.py:267은 max(작은 ping 평균, 큰 ping 평균)에서 정상 ping(작은 ping 기준)을 뺀다. 큰 ping(1472바이트, rule_diagnoser.py:125)에 대응하는 정상값이 없다. 또 rule_diagnoser.py:128은 정상값이 None이면 NormalReading()(0ms)으로 바꿔 절대 임계로 판정한다. 그러니 같은 시나리오에서도 한 방식만 측정에 실패하면 A의 판정 기준이 방식마다 달라질 수 있다.

영향 크기는 확인하지 못했다. 기록을 읽지 않았다. rule_diagnoser.py:50 주석의 평소 RTT 1ms 미만과 SLOW_PATH_MS=10(rule_diagnoser.py:51)을 보면 잡음 영향은 작을 것으로 보이나 추정이다. 채점(scoring.py)은 normal을 쓰지 않으므로 점수에는 직접 영향이 없다(grep으로 확인).

정리: 문서 문구 수정(같은 값 → 방식마다 같은 라운드에서 잰 값)과 NORMAL_PING_COUNT를 PING_COUNT에 맞추는 것, 또는 시나리오 인스턴스당 한 번 재서 공유하는 것 중 하나가 필요하다. 공유하면 run_method_rounds 루프 구조를 바꿔야 한다.

### [low/high] llm_turns 기록이 임의 값을 받고, 키 존재 규칙을 깬다

- 관점: leak
- 위치: /home/tori/project/NetRunner/netrunner/toolbox.py:70-72, /home/tori/project/NetRunner/netrunner/referee.py:65-68 (주석), /home/tori/project/NetRunner/netrunner/referee.py:167-168

record_llm_turn(outcome, **summary: object)은 값의 형식과 길이를 검사하지 않는다. 현재 호출부는 고정 문구와 표준 라벨, 검사 번호만 넘기므로 원문 누수는 없다(diagnoser.py의 ContractError 메시지는 모두 고정 문자열이고, glm_baseline._parse_findings도 같다). 다만 진단기가 임의 문자열을 넘기면 심판 기록에 그대로 들어간다. 또 _new_record 주석은 '모든 키를 처음에 둔다'고 했는데 llm_turns는 값이 있을 때만 추가된다. 읽는 쪽이 키를 찾다가 KeyError를 낼 수 있다. 요약 필드를 str/int/목록으로 제한하고 길이 상한을 두거나, 키를 항상 두는 편이 낫다.

**검증**: 후보의 사실 주장은 파일을 열어 확인했고 대체로 맞다. 심각도는 낮다(현재 실제 결함은 없고, 방어 부재와 규칙 불일치). confidence: 코드 사실은 high, 영향 판단은 medium. 경로는 모두 /home/tori/project/NetRunner 아래다.

맞는 부분
- toolbox.py:70-72 record_llm_turn(outcome, **summary: object)는 값의 타입, 길이, 개수를 전혀 검사하지 않는다. 같은 파일 74-76행의 사본도 그대로 돌려준다.
- referee.py:67 주석은 "읽는 쪽이 키 유무를 따로 판단하지 않도록 모든 키를 처음에 둔다"고 적는다. 그런데 _new_record(65-86행)의 반환 dict에는 llm_turns가 없고, referee.py:167-168에서 값이 있을 때만 추가된다. 자기 주석의 규칙을 깬 것이 맞다.
- 현재 호출부는 고정 문구, 표준 라벨, 검사 번호만 넘긴다. diagnoser.py:191, 196, 217-220, 246과 glm_baseline.py:79, 84, 91-93을 확인했다. reason의 원천인 diagnoser.py:272, 277, 279, 283, 289와 glm_baseline.py:102-123(_parse_findings)은 모두 고정 문자열이다. findings는 lookup_fault로 정규화한 라벨만 넣는다. 원문 누수는 현재 없다.
- KeyError는 잠재 위험이다. 저장소 안에서 rec["llm_turns"]를 인덱싱해 읽는 코드는 없다(netrunner/ 전체 grep). 테스트(test_glm_diagnoser.py:92, 221)는 해당 라운드에서만 읽는다.

후보가 놓친 보강점
- contracts.py:46, 54, 58의 ContractError 메시지는 {v!r}로 모델이 준 원값을 넣는다. 지금은 diagnoser.py:280-283이 Finding.from_dict 실패를 고정 문자열로 감싸서 막고 있다. 그러나 diagnoser.py:196과 glm_baseline.py:84는 str(exc)를 그대로 기록하므로, 이 감싸기가 빠지면 모델 원문이 심판 기록에 들어간다. 방어선이 감싸기 한 줄뿐이라는 점이 실제 위험이다. 가장 강한 근거다.
- docs/interfaces.md 기록 항목(202-205행)은 proposal_failed의 빈 목록을 적지만 llm_turns는 어디에도 적지 않는다(grep 확인).
- 직렬화 충돌은 없다. referee.py:271이 json.dumps(default=repr)를 써서 임의 객체도 쓰기 실패 없이 기록된다.
- 호출 횟수와 크기에 상한이 없다. 내장 진단기는 diagnoser.py:138과 glm_baseline.py:70 루프 안에서만 부르므로 현재는 묶여 있다. 제3의 진단기는 상한 없이 기록을 키울 수 있다.

권장(후보와 같은 방향, 보강)
- _new_record에 llm_turns: []를 두고 항상 기록한다.
- record_llm_turn에서 키 이름을 허용 목록으로 제한하고, 값은 str, int, bool과 짧은 목록만 허용하며 길이와 개수 상한을 둔다.
- docs/interfaces.md 기록 항목에 llm_turns를 추가한다.

### [low/high] diagnosis.trace가 검사 원문을 두 번 저장하고, 방식별로 채워지는 방식이 다르다

- 관점: leak
- 위치: /home/tori/project/NetRunner/netrunner/diagnoser.py:260, /home/tori/project/NetRunner/netrunner/referee.py:165, /home/tori/project/NetRunner/netrunner/referee.py:172, /home/tori/project/NetRunner/netrunner/scoring.py:170 (주석), /home/tori/project/NetRunner/netrunner/diagnoser.py:322-337 (ReplayDiagnoser)

C 계열만 result.trace = tools.probes()를 채운다. 그래서 rec['diagnosis']['trace']에 검사 출력 원문이 rec['probes']와 같은 내용으로 한 번 더 들어간다. A와 B는 trace가 비어 있다. 채점은 probes만 보므로(scoring.py:170) 점수 누수는 없다. 다만 ReplayDiagnoser는 trace의 도구와 인자를 다시 실행하므로, 라이브 기록의 diagnosis를 재생 입력으로 옮기면 trace가 실행 목록처럼 동작한다. 기록 크기도 불필요하게 커진다.

**검증**: 중복 저장과 방식별 채움 차이는 실제다(confidence: 사실 high, 심각도 low). C 계열(GlmDiagnoser, C·C-1·C-2)은 diagnoser.py:260에서 result.trace = tools.probes()를 채우고, referee.py:165 rec["probes"]와 referee.py:172 rec["diagnosis"]에 같은 출력이 두 번 들어간다. tests/test_glm_diagnoser.py:88이 둘의 동일성을 고정하므로 중복은 의도된 설계다. 따라서 "불필요"라는 표현은 과장이다. 점수 누수는 없다. scoring.py는 probes=toolbox.probes()만 받고 trace를 읽지 않는다.

정정할 점은 세 가지다. (1) "A와 B는 trace가 비어 있다"는 부정확하다. HttpDiagnoser(diagnoser.py:58-70, method "A")는 창구 밖 Probe를 trace에 넣는다. 이 코드는 369e7e2에도 있었고 http_demo.py:31에서만 쓰인다. 등록된 rules, glm-b, none은 trace가 비어 있다. (2) ReplayDiagnoser(diagnoser.py:322-337)가 trace를 다시 실행하는 것은 docstring(308-313)이 밝힌 설계다. 현재 재생 경로(__main__.py:139-144)는 fixture의 *.diagnosis.json만 받으므로 라이브 기록을 재생 입력으로 옮기는 코드 경로는 없다. ReplayRunner.from_diagnoses(lab.py:112-114)도 trace를 저장 출력으로 읽으므로 trace는 재생 입력 형식으로도 쓰인다. (3) scoring.py:170 주석의 "Diagnoser가 적은 diagnosis.trace"는 C에서 더 이상 맞지 않는 낡은 설명이다.

덧붙이면, 방식 A의 HttpDiagnoser는 probe를 창구로 실행하지 않아 probes가 비고, 근거 "probe:http-1"은 scoring.py:126-128에서 "실행 기록에 없는 검사"로 판정될 가능성이 크다(실행으로는 확인하지 않음, confidence medium). 이 파일은 diff 범위 밖이다.

### [low/medium] Diagnoser가 받는 Toolbox 객체가 실험망 객체를 그대로 들고 있다(기존 구조)

- 관점: leak
- 위치: /home/tori/project/NetRunner/netrunner/toolbox.py:46, /home/tori/project/NetRunner/netrunner/referee.py:53-56 (runner=lab), /home/tori/project/NetRunner/netrunner/diagnoser.py:57 (diagnose(brief, tools: Toolbox))

Toolbox는 self._runner에 실험망 객체를 저장하고, 실험망 객체(DockerLab)에는 inject와 reset이 있다. Diagnoser는 Toolbox 객체 전체를 받으므로, 사람이 짠 Python 진단기는 tools._runner.inject나 reset을 호출해 창구를 우회할 수 있다. GLM 경로는 모델이 JSON만 내므로 실제 위험은 낮다. 그래도 'Diagnoser에게는 RoundBrief와 도구 창구만 넘긴다'는 경계가 실제 객체 수준에서는 보장되지 않는다. 이번 diff의 변경이 아니고 기존 구조다. 창구 노출을 좁히는 facade를 두는 것이 낫다.

**검증**: 사실은 맞고 기존 구조다. toolbox.py:46 `self._runner = runner`는 369e7e2의 45행과 같고, 진입점이 lab을 runner로 넘긴다(__main__.py:201, 450의 `runner=lab if ...`). 그래서 Python 진단기는 `tools._runner`로 DockerLab의 inject/reset에 닿을 수 있다. GLM 경로는 모델이 JSON만 내므로 위험이 낮다. diagnoser.py의 GLM 경로는 tools.call, specs, record_llm_turn만 쓴다.

보정할 점이 있다.
(1) 인용 위치가 틀렸다. referee.py:53-56은 self.lab과 self.runner를 저장할 뿐이고, lab→runner 연결은 __main__.py:201, 450이다. diagnoser.py:57은 docstring 안이며, diagnose 시그니처는 39, 52, 110, 322행이다.
(2) 채점 무결성에는 `_record`(toolbox.py:54)가 더 직접적인 경로다. 진단기가 이를 고치면 probes()(64행)에 위조 검사가 실려 채점 근거가 바뀐다.
(3) toolbox.py:53의 "Diagnoser가 고칠 수 없게 숨기고"는 밑줄 관례일 뿐 강제가 아니다. 369e7e2에도 같은 주석이 있다.
(4) facade는 같은 프로세스의 Python 코드를 막지 못한다. 진단기가 DockerLab을 직접 import하면 우회할 수 있다. CLAUDE.md도 "전달 경계는 코드가 넘기는 것만 막으므로"라고 적고 에이전트 파일 접근은 별도로 막는다. 따라서 이 문제는 객체 수준 보안이 아니라 설계 위생과 테스트 문제로 보는 것이 맞다.

심각도는 낮다(confidence: 사실 관계 high, 심각도 medium). 현실적 조치는 창구에서 runner를 빼고 호출 함수만 넘기거나, 테스트로 `_runner`와 `_record` 접근을 막는 것이다.

### [low/high] 측정 실패 경로를 검증하는 테스트가 없다

- 관점: referee
- 위치: tests/test_normal_reading.py (test_measure_normal_leaves_missing_values_empty는 거부 경우만 본다)

'측정 실패는 라운드를 무효로 만들지 않는다'를 확인하는 테스트가 없다. 실험망 run_probe가 예외를 던지는 경우는 Toolbox.call이 이미 거부로 바꿔서 _normal_reading의 except까지 가지 않으므로, 실제로 어느 가드가 막는지도 테스트로 고정돼 있지 않다. 측정 중 runner 예외 → 라운드 scored, reset 실행, brief.normal이 None임을 확인하는 테스트를 추가한다. 현재 uv 환경에서 전체 테스트 493 통과, 54 건너뜀, ruff check 통과를 확인했다.

**검증**: 핵심 주장은 맞다. 측정 실패가 라운드를 무효로 만들지 않는다는 심판 수준 테스트가 없다. tests/test_normal_reading.py의 referee 테스트는 측정 성공(116행)과 측정 끔(130행) 두 개뿐이다. referee.py:201-203의 except 경로는 어떤 테스트도 타지 않는다. 다만 후보의 세부 주장 세 가지가 틀렸다. (1) 제안한 기대값 "brief.normal이 None"은 run_probe 예외 경우에 틀리다. toolbox.py:92-94가 예외를 거부로 바꾸므로 measure_normal은 모든 값이 None인 NormalReading을 돌려준다. 저장소 밖 scratchpad에서 확인한 결과 status는 scored, reset_verified는 True, brief.normal은 NormalReading(None…)이었다. brief.normal이 실제로 None이 되는 것은 파서가 예외를 낼 때뿐이다(ping 출력 "min/avg/max = 0.1/1.2.3/0.5"로 재현, read_ping의 float 변환 실패, referee.py:202로 들어감). (2) "가드가 테스트로 고정돼 있지 않다"는 틀렸다. tests/test_toolbox.py:98 test_runner_failure_and_exception_are_rejections가 runner 예외를 거부로 고정한다. 빠진 것은 측정 경로에서 그 가드가 라운드를 지킨다는 심판 수준 고정이다. (3) test_measure_normal_leaves_missing_values_empty(70행 부근)는 "거부 경우"가 아니다. dig 시간 초과와 ping 0 응답은 FakeLab에서 ProbeResult(True)로 성공한 검사라서 값만 None이 된다. 그러므로 제목 "측정 실패 경로를 검증하는 테스트가 없다"는 범위가 넓다. 권장: 제목을 "측정 실패가 라운드를 무효로 만들지 않는다는 심판 수준 테스트가 없다"로 좁히고, 런너 예외 경우의 기대값을 scored, reset_verified True, normal 값 전부 None으로 쓰고, brief.normal None 경우는 파서 예외 입력으로 따로 고정한다. 전체 테스트 수치(493/54)와 ruff는 다시 돌리지 않았다. 저장소는 변경하지 않았다(git status 깨끗). 스크래치 스크립트: /tmp/claude-1000/-home-tori-project-NetRunner/a09394b2-f36e-40d7-8c76-dc311a3cc260/scratchpad/check_normal.py. 확신도 높음.

### [low/high] 측정용 Toolbox 생성이 try 블록 밖에 있다

- 관점: referee
- 위치: netrunner/referee.py:197-205 (199행 tools = Toolbox(...))

_normal_reading에서 Toolbox 생성이 try 밖에 있다. 생성자가 예외를 내면 측정 실패는 값 없이 넘긴다는 보장이 깨지고, 예외가 run_round를 빠져나가 run_fixed_rounds와 run_match가 중단된다. 발생 가능성은 낮지만(LabInfo 필드 접근 정도) 생성도 try 안에 넣으면 된다.

**검증**: 후보의 사실관계는 파일로 확인되어 real=true로 본다(확신 높음). 다만 발생 가능성은 낮다.

근거
- 위치: referee.py:199 `tools = Toolbox(...)`가 try(200행)보다 앞이고, 예외 흡수(202-203)와 finally(204-205)가 생성을 감싸지 않는다. 202행 주석의 "측정 실패는 라운드를 무효로 만들지 않고 값 없이 넘긴다"는 보장과 어긋난다.
- 생성자 실패 조건: toolbox.py:49 `set(lab.enabled_tools)`. LabInfo.load(validate.py:92-98)는 타입을 검사하지 않으므로 config/lab.json에 `"enabled_tools": null`이 있으면 TypeError가 난다. 직접 실행해 확인했다. 정상 설정에서는 일어나지 않는다.
- 전파: run_round의 바깥 try(113행)는 except 없이 finally만 있어 예외가 빠져나간다. run_fixed_rounds(netrunner/__main__.py:145)와 run_match(referee.py:253)에도 잡는 곳이 없어 중단된다. finally는 정상화 확인과 _append를 실행하지만 end()가 불리지 않아 기록의 status는 실행 중 값으로 남는다(_new_record 75행).

후보 수정안의 보완
- "생성도 try 안에 넣으면 된다"는 불완전하다. 생성만 옮기면 finally의 tools.close()가 할당되지 않은 변수를 참조해 finally에서 다시 예외가 난다(Python 의미). 생성과 close를 함께 감싸는 중첩 try로 바꿔야 한다.

같은 패턴의 다른 지점
- referee.py:153 `toolbox = Toolbox(...)`도 진단 try(155행)보다 앞에 있어, 생성 실패가 "진단 실행 오류" 매핑을 거치지 않고 run_round 밖으로 나간다. 이 줄은 369e7e2 146행에도 이미 있던 코드다.

테스트
- tests/test_normal_reading.py에는 측정 예외가 값 없이 넘어가는 경로를 검증하는 테스트가 없다(raise나 Exception 검색 결과 없음).

확인하지 않은 것: ~/netrunner-private 내용은 읽지 않았고, 저장소 파일은 수정하지 않았다.

### [low/high] llm_turns 키를 조건부로만 넣어 기록 형식이 흔들린다

- 관점: referee
- 위치: netrunner/referee.py:67-91 (_new_record), 167-168

_new_record 주석은 읽는 쪽이 키 유무를 따로 판단하지 않도록 모든 키를 처음에 둔다고 적었는데, llm_turns만 진단 뒤에 조건부로 넣는다. 진단 전에 끝난 라운드 기록에는 키가 없다. _new_record에 llm_turns: []를 넣는다.

**검증**: 주장은 맞다(확신 높음). 근거: netrunner/referee.py:67 주석이 "모든 키를 처음에 둔다"고 적었고, _new_record(68-91)에는 llm_turns가 없다. 키는 167-168에서 진단 try의 finally 안 `if turns := toolbox.llm_turns()`일 때만 들어간다. 검증 거부, 정상 확인 실패, 주입·재현 실패로 끝난 라운드는 진단 try(155 이후)에 들어가지 않으므로 키가 없다. 진단을 거쳐도 LLM 턴이 없는 rules, none 방식 라운드도 키가 없다. 조건문은 f822bfe(2026-12-01)에서 추가됐고, 주석은 3d5f9d70(2026-11-06)에 있어 주석 규칙과 어긋난다. 실제 영향은 작다. netrunner 전체에서 llm_turns를 읽는 코드는 없고(grep), 테스트 tests/test_glm_diagnoser.py:92, 221-223은 GLM 라운드만 본다. 제안 수정(`llm_turns: []` 추가)은 맞지만 두 가지를 덧붙인다. (1) 기본값을 두면 167-168의 if가 같은 규칙을 한 번 더 적으므로, finally에서 무조건 대입하는 편이 낫다. (2) SCHEMA_VERSION은 "0.1"(netrunner/__init__.py:3) 그대로라 기존 JSONL에는 여전히 키가 없으니, 읽는 쪽은 키 부재를 처리해야 한다.

### [low/medium] Referee 인자 measure_normal이 import한 함수 이름과 겹친다

- 관점: referee
- 위치: netrunner/referee.py:32 (import), 51 (인자), 59 (self.measure_normal), 201 (호출)

__init__의 bool 인자 measure_normal이 같은 모듈에서 import한 함수 measure_normal과 이름이 같다. 201행은 모듈 함수를 부르고 self.measure_normal은 bool이라 동작은 맞지만, 다음에 고치는 사람이 잘못 읽기 쉽다. 플래그 이름이나 import 방식을 바꾼다.

**검증**: 지적한 이름 겹침은 실재한다. 다만 동작 결함이 아니라 가독성 문제이므로 심각도는 낮다. 근거: netrunner/referee.py:32이 `from .normal_reading import NORMAL_TOOLS, measure_normal`로 모듈 함수를 가져오고, :51은 `measure_normal: bool = False` 인자, :59는 `self.measure_normal = measure_normal`이다. :201은 `_normal_reading` 메서드 안의 `return measure_normal(tools, url)`로, 이 메서드에는 지역 이름이 없어 모듈 함수로 해석된다. 따라서 :201은 올바르게 동작한다. 인자는 `__init__` 지역 변수라 다른 곳을 가리지 않고, :197의 `self.measure_normal`은 bool로 읽는다. 호출부는 키워드 `measure_normal=`로 넘긴다(netrunner/__main__.py:202, :451, tests/test_normal_reading.py:103-109, tests/test_methods.py:64). 고칠 때는 함수 쪽 alias(`from .normal_reading import measure_normal as read_normal`)를 쓰면 호출부와 테스트를 건드리지 않아 변경이 가장 작다. 플래그 이름을 바꾸면 __main__.py 2곳과 테스트 2곳을 함께 고쳐야 한다.

### [low/high] 정상 ping 표본 수와 규칙 방식의 ping 표본 수가 다르고, 정상값 필드 일부는 규칙이 읽지 않는다

- 관점: referee
- 위치: netrunner/normal_reading.py:19 (NORMAL_PING_COUNT = 5), netrunner/rule_diagnoser.py:57 (PING_COUNT = 10), 128·212·267행

정상 ping은 5회인데 방식 A의 작은 ping은 10회라, 같은 작은 ping 평균을 기준선과 비교하면서 표본 수가 다르다. 같은 값으로 맞추거나 이유를 주석에 적는다. 또 NormalReading의 dns_ms, alt_dns_ms, connect_ms, total_ms는 규칙 방식이 읽지 않고(rule_diagnoser는 lookup_ms와 ping_ms만 읽음) GLM 프롬프트에만 들어간다. 문서가 모든 방식에 같은 기준처럼 읽히므로 어느 방식이 어떤 값을 쓰는지 적는다.

**검증**: 후보의 핵심 주장은 파일로 확인된다. 다만 설명이 좁은 부분과 문서 문제가 있다. 정답·기록 파일은 읽지 않았다.

1. 표본 수 불일치 (맞음): normal_reading.py:19 NORMAL_PING_COUNT=5(:39에서 사용), rule_diagnoser.py:57 PING_COUNT=10(:123에서 사용, :266-267에서 기준선과 비교). 두 상수 모두 이유 주석이 없다. 정상 RTT가 약 0.4ms라 실제 영향은 작을 수 있다.

2. 후보보다 넓은 문제 (설명이 좁음): rule_diagnoser.py:266은 작은 ping과 큰 ping(1472바이트, 3회)의 평균 중 최댓값을 :267에서 정상 ping_ms와 비교한다. 정상값은 기본 크기 56바이트(tools.py:151) 작은 ping 5회다. 큰 패킷 평균이 크기 때문에 높게 나오면 지연으로 오판할 수 있다. 실측 없이 코드로만 본 추론이다(confidence=medium).

3. GLM 'ping'의 조건도 다름 (추론, confidence=medium): diagnoser.py:120은 count를 생략해 기본 4회(docker_lab.py:79, tools.py:150)이고 호스트는 이름(diagnoser.py:115, 120)이다. 정상값은 DNS가 알려 준 IP로 잰다(normal_reading.py:36-39, rule_diagnoser.py:139-146). 이름 확인이 다른 주소를 주면 비교 대상이 달라진다.

4. 필드 사용 (맞음): rule_diagnoser.py가 읽는 normal 필드는 lookup_ms(:212)와 ping_ms(:267)뿐이다. dns_ms, alt_dns_ms, connect_ms, total_ms는 이 파일 어디에서도 읽히지 않는다(grep 확인). 이 값들은 asdict로 GLM 입력에 그대로 들어간다(diagnoser.py:152, glm_baseline.py:52).

5. 문서 (맞음, 추가 오류 있음): docs/interfaces.md:87은 다섯 방식이 같은 값을 받는다고만 쓰고 방식별 사용 필드는 적지 않는다. 또 docs/status-2026-12-01.md:9의 'GLM 방식은 아직 이 값을 쓰지 않는다'와 남은 일 표 1번 행은 0167512 이후의 f822bfe가 GLM 입력과 프롬프트에 정상값을 넣은 현재 코드와 어긋난다(diagnoser.py:156-158, glm_baseline.py:56-60). 이 오류는 후보가 짚지 않은 부분이다.

### [low/medium] 진단기 모듈이 Breaker 모듈의 예외에 의존한다

- 관점: referee
- 위치: netrunner/diagnoser.py:20, netrunner/glm_baseline.py:10 (from .breaker import CompletionError)

진단기가 breaker.py의 CompletionError를 가져온다. CLAUDE.md는 모듈 사이 의존을 최소로 두라고 하므로, LLM 호출 실패 예외는 공통 쪽(예: glm_client.py 또는 contracts.py)으로 옮기는 편이 맞다. 동작에는 문제가 없다.

**검증**: 실제 문제다. 다만 동작 영향은 없고 심각도는 낮다(confidence: high, 파일을 직접 확인). 근거: netrunner/diagnoser.py:20과 netrunner/glm_baseline.py:10이 모두 `from .breaker import CompletionError`를 쓴다. 두 줄은 f822bfe에서 추가되어(git log -S로 확인) 이번 diff 범위에 든다. CLAUDE.md의 "모듈끼리의 의존은 최소로" 기준에서 진단기 모듈이 Breaker 모듈을 직접 참조하는 것은 맞다. 반박할 점은 제안된 위치 중 glm_client.py다. breaker.py:157이 CompletionError를 잡으므로 glm_client로 옮기면 Breaker 모듈이 GLM 클라이언트에 의존하게 되어 방향이 뒤집힌다. 더 맞는 위치는 contracts.py다. 같은 파일에 ContractError(contracts.py:30)가 이미 공통 예외로 있다. 또 diagnoser.py는 이미 glm_client.py:18을 거쳐 breaker를 간접 로드하므로 import 그래프가 새로 넓어진 것은 아니고, 직접 참조만 줄이는 정리다. 수정 권고는 CompletionError를 contracts.py로 옮기고 breaker, glm_client, diagnoser, glm_baseline이 거기서 가져가게 하는 것이다(테스트의 `from netrunner.breaker import CompletionError`는 재노출하거나 함께 고친다).

### [low/high] 상태 문서의 GLM 설명이 HEAD와 맞지 않는다

- 관점: referee
- 위치: docs/status-2026-12-01.md:9

'GLM 방식은 아직 이 값을 쓰지 않는다'는 0167512 시점 문장이다. f822bfe가 diagnoser.py:151과 glm_baseline.py:51에서 normal을 프롬프트에 넣었으므로 지금 HEAD와 다르다. 재측정 계획(표 2번)을 세우는 사람이 헷갈릴 수 있다.

**검증**: 후보 지적은 사실이다(confidence: high). 현재 HEAD에서 GLM 방식은 정상값을 쓴다. netrunner/diagnoser.py:151-152가 brief.normal을 프롬프트 데이터에 넣고, netrunner/glm_baseline.py:51-52도 같다. 프롬프트 문구도 diagnoser.py:155-158, glm_baseline.py:56-58에 정상값 사용 지시가 있다. 이 변경은 f822bfe(#119, PR #127)에서 들어왔다. docs/status-2026-12-01.md:9의 "GLM 방식은 아직 이 값을 쓰지 않는다"는 0167512 시점 문장이라, 그 커밋 기준으로는 맞았다. 문서 3행이 "기준은 main dd9d4ed"라고 밝히고 있어 완전한 오독은 아니다. 다만 f822bfe가 0167512 뒤에 들어왔고 문서는 그 뒤로 갱신되지 않았다(0167512..HEAD 사이 문서 변경 0줄). 그래서 문서가 현재 상태와 어긋난다. 이 문제는 지적보다 범위가 넓다. 15행 표의 1번 "B·C 계열 프롬프트에 정상값 넣기, N1 전용 힌트 빼기, 큰 ping 유지"도 f822bfe에서 이미 끝났다. N1 힌트 문장(이 실험망의 정상 왕복 시간은 약 1ms다)은 f822bfe에서 빠졌고 grep으로 netrunner/에 남아 있지 않다. ping_large도 HEAD에 있다(diagnoser.py:121). 그러므로 2번 재측정의 "1번 대기"도 이미 풀린 상태다. 권고: 9행을 고치고 표 1번을 완료로 바꾸거나, 문서 기준 커밋을 명시해 두 줄 모두 현재 상태로 갱신한다.

### [low/medium] GLM 진단의 검사 출력이 기록에 두 번 들어간다

- 관점: referee
- 위치: netrunner/diagnoser.py (GlmDiagnoser.diagnose 끝의 result.trace = tools.probes()), netrunner/referee.py:165 (rec['probes'])

같은 검사 출력(최대 20,000자)이 rec['probes']와 rec['diagnosis']['trace']에 두 번 기록된다. GLM 방식 기록 크기가 대략 두 배가 된다. trace 대입이 보고서의 옛 기록 폴백 때문이라면 그 이유를 주석에 적고, 아니라면 뺀다.

**검증**: 실제 중복이다. 근거: netrunner/diagnoser.py:260 `result.trace = tools.probes()`는 f822bfe9(2026-12-01)에서 추가됐다. 직전 버전(git show f822bfe^)의 GlmDiagnoser에는 trace 대입이 없었다. referee.py:113(`rec["diagnosis"] = asdict(diagnosis)`)과 referee.py:165(`rec["probes"] = ...`)는 같은 목록(toolbox.probes(), 사이에 검사 없음)을 두 번 담는다. referee.py:165는 e93d4d4f(2026-11-13)부터 있던 정상 기록이고, 중복을 만든 것은 diagnoser.py:260이다.

옛 기록 폴백 때문이 아니다. report.py:402는 `"probes" in r`이 거짓인 옛 기록에서만 diagnosis.trace를 읽고, referee.py:84의 _new_record가 모든 새 기록에 probes 키를 두므로 새 기록은 폴백을 타지 않는다. 따라서 후보의 기준대로 빼는 것이 맞다.

크기: toolbox.py:21, 97, 132-135에서 출력당 20,000자로 자르고, Limits.max_tool_calls 기본값은 20(contracts.py:131)이라 중복분은 최대 약 40만 자다. 전체 기록이 정확히 두 배가 되는지는 측정하지 않았다(confidence: medium).

뺄 때 함께 고칠 곳:
1. tests/test_glm_diagnoser.py:88-89가 중복을 단언한다(f822bfe9가 추가). 줄을 빼면 실패하므로 함께 고친다.
2. 재생 경로는 diagnosis.trace를 읽는다: lab.py:114(ReplayRunner.from_diagnoses), diagnoser.py:330(ReplayDiagnoser.diagnose), __main__.py:17-20(저장된 *.diagnosis.json). 현재 fixtures/first_integration, scoring_examples의 진단 파일은 이미 trace를 가진다. netrunner/ 안에 GLM 기록의 diagnosis를 .diagnosis.json으로 옮기는 코드는 없어서, 빼도 현재 재생은 깨지지 않는다. 옮기는 도구를 만들면 probes를 trace로 옮겨야 한다.
3. docs/interfaces.md:162의 "trace는 옛 형식과 호환하려고 남긴 칸"은 재생이 이 칸을 읽으므로 부정확하다. 함께 고친다.
rule_diagnoser.py와 glm_baseline.py는 trace를 대입하지 않으므로, 빼면 모든 방식의 diagnosis.trace가 []로 통일된다. scoring.py:170은 채점이 diagnosis.trace를 보지 않는다고 적어 이번 변경과 맞는다.

대안(trace를 남기고 rec["probes"]를 빼는 쪽)은 report.py:402와 여러 테스트가 probes에 기대므로 변경이 더 크다. 읽기만 했고, ~/netrunner-private의 정답·기록 파일은 열지 않았다.

### [low/low] read_dig의 주소 수집 범위와 min() 선택이 숫자 순서와 다를 수 있다

- 관점: referee
- 위치: netrunner/probe_output.py (read_dig의 A 레코드 정규식), netrunner/normal_reading.py:34, netrunner/rule_diagnoser.py:144·176

read_dig은 dig 출력 전체에서 A 레코드를 모으므로 ADDITIONAL 섹션의 글루 레코드도 포함될 수 있다. min()은 문자열 사전순이라 '172.20.0.9'보다 '172.20.0.10'이 작게 나온다. 방식 A와 정상값 측정이 같은 min()을 쓰므로 서로는 일관되지만, 실험망이 A 레코드를 여럿 주면 선택되는 주소가 숫자 순서와 달라질 수 있다. 현재 실험망에서 실해 가능성은 낮아 신뢰도는 낮다.

**검증**: 사실 확인됨, 영향은 낮은 잠재 문제. 신뢰도 높음(동작 확인). (1) probe_output.py:56의 정규식은 dig 출력 전체에서 `IN A` 줄을 모으므로 ADDITIONAL 섹션의 A 글루도 들어간다. 합성 출력에 ADDITIONAL의 10.9.9.9를 넣고 read_dig을 돌려 집합에 포함되는 것을 확인했다. (2) min()은 문자열 사전순이라 {172.20.0.9, 172.20.0.10}에서 .10을 고른다(확인함). 다만 결과는 결정적이고, 주소 선택은 경로를 잴 한 주소를 고르는 것이라 판정에 직접 영향이 없다. 코드와 문서 어디에도 숫자 순서를 약속하지 않는다. 방식 A와 정상값 측정은 같은 우선순위(alt, 그다음 primary)와 min을 쓴다(rule_diagnoser.py:139-144, normal_reading.py:37-38). 글루 포함만이 실제로 엉뚱한 주소를 고를 수 있는 경로인데, 실험망 dnsmasq가 A 질의에 ADDITIONAL A를 넣는지는 확인하지 못했다(lab/start.sh:21, compose.yaml:33-49). 테스트 픽스처(tests/test_rule_diagnoser.py:28-37)와 tests/test_normal_reading.py는 단일 A만 다뤄 여러 주소와 글루 경우를 검증하지 않는다. 인용 교정: min() 위치는 normal_reading.py:38이고 :34는 read_dig 호출이다. rule_diagnoser.py:176의 min은 경로 주소가 아니라 DNS 불일치 문구에 쓰는 주소다. 정답·기록 파일은 읽지 않았고 파일은 수정하지 않았다.

### [low/high] [확인 통과] 측정 위치, reset 보장, 파싱과 시간 초과 처리에는 이상이 없다

- 관점: referee
- 위치: netrunner/referee.py:113-193, 195-205, netrunner/probe_output.py, netrunner/docker_lab.py:62-100, 158-200

정상값 측정은 검증(115행) 뒤, 정상 확인(125-128행) 뒤, 주입(133행) 앞에서 실행된다. 검증에서 거부된 라운드는 실험망을 건드리지 않고 log가 비어 reset도 하지 않는다. 실험망을 건드린 라운드는 finally에서 reset과 health_check_after를 실행한다. 측정은 log에 기록되지 않지만 health_check가 먼저 log를 남기므로 reset 조건은 유지된다. 측정 검사는 진단기 창구, 검사 한도, elapsed, rec['probes']에 들어가지 않는다(test_normal_reading.py:113-125 확인). probe_output의 정규식은 busybox와 iputils ping 요약, dig 기본 출력, curl -w 형식과 맞다. 실험망 명령 시간 초과는 _run이 exit_code None으로 돌려주고 run_probe가 거부로 바꾸므로 예외가 새지 않는다. read_curl의 int(exit_code)는 [\d.]+ 정규식이라 소수점이 들어오면 ValueError가 날 수 있으나, run_probe의 출력 형식상 그런 값은 나오지 않는다.

**검증**: real=true는 후보의 "이상 없음" 주장이 코드로 확인되어 반박하지 못했다는 뜻이다(confidence: high). 항목별 확인:

1. 측정 위치: referee.py:115 검증, 121-122 거부 반환, 125-128 정상 확인, 129 _normal_reading, 133 주입 순서가 맞다.
2. reset 보장: 검증 거부 라운드는 step을 거치지 않아 log가 비고, finally의 188행 `if log:`에서 reset을 건너뛴다. 실험망을 건드린 라운드는 log가 비지 않아 189-190행 reset과 health_check_after가 실행된다. 측정은 log를 쓰지 않지만 125행 health_check가 먼저 log를 남긴다.
3. 측정 격리: 측정은 NORMAL_TOOLS로 따로 연 Toolbox를 쓰고(referee.py:199), rec["probes"]와 score에 들어가지 않는다. tests/test_normal_reading.py:124-125가 이를 검사하며, .venv로 이 파일 8개 테스트를 실행해 모두 통과했다. 저장소 상태는 바뀌지 않았다.
4. 파싱: probe_output.py의 read_ping, read_dig, read_curl에 busybox·iputils ping 요약, dig 기본 출력, curl -w 샘플(성공, 실패, 음수 exit_code, None)을 넣어 본 결과 값이 맞게 나왔다. 출력 형식은 docker_lab.py의 명령 문자열(run_probe)과 맞다.
5. 시간 초과: _run의 TimeoutExpired 분기는 exit_code None을 돌려주고, run_probe의 ping, dig, curl, openssl, tracepath 분기는 ok가 False가 되어 ProbeResult(False)로 거부된다. read_curl의 int(exit_code)는 정수 returncode 출력에서만 나오므로 ValueError가 날 수 없다. 음수 코드는 regex에서 걸러져 None이 된다.

보충(반박은 아님): _run의 subprocess timeout은 docker compose exec 클라이언트만 죽이고 컨테이너 안 프로세스는 남을 수 있다. docker_lab.py의 _run은 이 diff에서 바뀌지 않은 기존 코드다(confidence: medium). 측정 명령의 시간이 20초 제한 안에 드는 값이라 이 diff의 흐름에는 영향이 작다. 결론은 후보의 "이상 없음" 판단이 맞다는 것이다.

### [low/high] GLM 라운드 기록의 diagnosis.trace가 probes 전체 사본이라 기록 크기가 두 배가 됨

- 관점: diag
- 위치: netrunner/diagnoser.py:260, netrunner/referee.py:165-172, tests/test_glm_diagnoser.py의 trace == probes 단정

result.trace = tools.probes()로 검사 원문 출력(검사당 최대 20,000자)이 rec['probes']와 rec['diagnosis']['trace']에 두 번 들어간다. 채점은 probes만 보고(scoring.py:170 주석), 방식 A(RuleDiagnoser)는 trace를 채우지 않으며 HttpDiagnoser는 자체 검사 하나만 넣어 방식마다 기록 스키마가 다르다. 테스트가 중복을 의도로 고정했으므로, 재생(ReplayDiagnoser)용이라면 기록 설명과 용량 계산에 넣고, 아니면 제거한다.

**검증**: 후보는 사실이다. 확신은 높다(파일 직접 확인). 채점 오류가 아니라 기록 용량과 스키마 문제다.

1. 중복: netrunner/diagnoser.py:260 `result.trace = tools.probes()`(f822bfe에서 추가). referee.py:165 `rec["probes"]`와 referee.py:172 `rec["diagnosis"] = asdict(diagnosis)`에 같은 Probe 목록이 두 번 들어간다. toolbox.py:97이 출력을 20,000자로 자르므로 검사당 최대 그만큼 중복된다. 출력이 기록의 대부분이면 "두 배"는 근사로 맞다.

2. 재생용이라는 근거는 없다. 새 라운드 기록의 diagnosis.trace를 읽는 코드가 없다. report.py:402은 "probes" 키가 있으면 probes를 쓰고, referee.py:78이 probes를 항상 초기화하므로 trace 대체 경로를 타지 않는다. scoring.py는 diagnosis.trace를 보지 않는다(scoring.py:170 주석, 파일 내 trace 참조 없음). ReplayDiagnoser(diagnoser.py:330)와 ReplayRunner.from_diagnoses(lab.py:114)가 읽는 trace는 `.diagnosis.json` 고정 세트 파일에서 온다(__main__.py:141). 라운드 기록은 재생 입력이 아니다.

3. 테스트와 문서: tests/test_glm_diagnoser.py:88의 `trace == probes` 단정은 f822bfe에서 함께 추가됐다. docs/interfaces.md:162는 trace를 "옛 형식과 호환하려고 남긴 칸"이라고 적어, 새 기록에 사본을 넣는 동작과 맞지 않는다.

4. 스키마 불일치도 실제다. A(RuleDiagnoser)와 B(glm_baseline.py:47)는 trace가 []. C 계열만 사본이다. ReplayDiagnoser는 diagnoser.py:337에서 trace를 []로 비우므로, 같은 C 방식이라도 재생 기록과 실측 기록의 trace가 다르다. HttpDiagnoser(diagnoser.py:70)는 자체 검사 http-1을 trace에만 넣고 probes에는 넣지 않는다. 다만 DIAGNOSER_IMPLS(__main__.py:96-103)에 없어 CLI에서는 닿지 않는다. 이 부분은 369e7e2 diagnoser.py:69에 이미 있던 코드다.

권고: 중복을 없앤다. 가장 단순한 방법은 diagnoser.py:260을 지우는 것이다(A·B와 같은 []). 그러면 tests/test_glm_diagnoser.py:88-89를 고치고, docs/interfaces.md:162에 "새 기록의 trace는 비어 있다"를 적는다. 고정 세트 파일로 굳힐 때는 rec["probes"]를 같은 Probe 형식으로 쓰면 된다.

### [low/high] 정상값 경로 선택과 1472 상수가 방식 A와 중복돼 한쪽만 바뀌면 어긋남

- 관점: diag
- 위치: netrunner/normal_reading.py:36-38 vs netrunner/rule_diagnoser.py:139-145 (_path_host); netrunner/diagnoser.py:121 vs netrunner/rule_diagnoser.py:56 (BIG_PING_SIZE)

normal_reading.py 주석은 '방식 A와 같이'라고 적고 같은 로직을 손으로 옮겼다. CLAUDE.md의 '같은 규칙이나 값을 두 곳에 적지 않는다'에 어긋난다. 1472도 diagnoser.py에 따로 있다. 한쪽만 바꾸면 정상값과 규칙이 다른 대상을 잰다. 경로 선택과 큰 ping 크기를 probe_output.py 또는 한 상수로 모은다.

**검증**: 실재하는 결함이다. 다만 1472 부분은 오독이 섞여 있어 제목과 결과 문장을 좁혀야 한다. (1) 경로 선택 중복은 확인됨: normal_reading.py:36-38은 rule_diagnoser.py:139-145 _path_host와 같은 규칙(alt, primary 순으로 min, 없으면 host)을 손으로 옮겼고, 36행 주석이 "방식 A와 같이"라고 적는다. probe_output.py:3-4는 이 해석을 한 곳에 두려는 의도인데 경로 선택은 빠져 있다. CLAUDE.md "같은 규칙이나 값을 두 곳에 적지 않는다"에 어긋난다. 두 구현을 묶는 교차 테스트도 없다(tests/test_normal_reading.py, tests/test_rule_diagnoser.py). 지금은 동작이 같지만 한쪽만 바뀌면 정상값과 규칙이 다른 주소를 잴 수 있다. (2) 1472 부분은 오독: normal_reading.py에 1472가 없다. 정상값은 NORMAL_PING_COUNT=5로 크기 인자 없이 잰다. 따라서 "정상값과 규칙이 다른 대상을 잰다"는 결과는 경로 선택에만 해당하고 1472에는 해당하지 않는다. 1472 중복 자체는 실재한다. diagnoser.py:121의 "ping_large" 리터럴은 이 diff(f822bfe)에서 추가됐고 rule_diagnoser.py:56 BIG_PING_SIZE와 따로 있다. 같은 값이 tools.py:81, 88, 151(인자 상한)과 tests/test_glm_diagnoser.py:455에도 있어, 후보가 빠뜨린 더 넓은 중복이다. 영향은 방식 간 큰 ping 크기가 어긋나거나 프롬프트 문구(diagnoser.py:163)가 낡는 정도이고 채점 경로에는 닿지 않는다. 한 곳으로 모으자는 수정 제안은 타당하다. 근거 인용에서 normal_reading을 1472 중복의 예로 드는 부분은 빼야 한다.

### [low/medium] 상태 문서의 테스트 수가 재현되지 않음

- 관점: tests
- 위치: docs/status-2026-12-01.md:3

dd9d4ed 아카이브를 git archive로 임시 디렉터리에 풀어 pytest를 돌리면 487 통과, 54 건너뜀이다. 문서는 481 통과, 60 건너뜀이라고 적었다. 합계 541은 같다. 건너뛰기는 NETRUNNER_INTEGRATION과 NETRUNNER_GLM 환경 변수로 정해지므로 실행 환경 차이로 보인다(추정). 문서에 실행 환경을 함께 적는 것이 좋다. HEAD에서는 493 통과, 54 건너뜀이다.

**검증**: 관찰은 맞고, 제안된 원인(환경 변수)은 틀렸다. 확신도: 재현과 원인 모두 high. 원인의 작성자 OS는 추정이다.
- 재현: dd9d4ed를 git archive로 임시 디렉터리에 풀어 저장소 .venv로 pytest를 돌리면 487 passed, 54 skipped다. HEAD는 493 passed, 54 skipped다. docs/status-2026-12-01.md:3의 481/60과 다르다. 합계 541은 같다.
- 환경 변수 원인은 아니다. NETRUNNER_INTEGRATION과 NETRUNNER_GLM은 tests/test_docker_lab.py, tests/test_run.py, tests/test_glm_client.py의 skipif 게이트다. 두 변수가 모두 없는 지금의 54개가 이 게이트로 건너뛴 수다. 변수를 켜면 건너뛰기는 줄어들 뿐 60으로 늘지 않는다.
- 실제 원인은 OS 분기다. tests/test_records.py:13의 posix_only(os.name != "posix")가 @posix_only가 붙은 6개 테스트(62, 69, 77, 90, 100, 110행)를 건너뛴다. 임시 복사본에서 이 조건을 항상 건너뛰도록 바꾸자 481 passed, 60 skipped로 문서 수치가 정확히 재현됐다. 작성자가 Windows에서 돌렸을 가능성이 크다(추정).
- 따라서 "재현되지 않음"은 사실이고, 문서에 실행 환경(OS, 두 환경 변수)을 적자는 제안도 맞다. 다만 원인을 환경 변수 차이로 쓴 부분은 OS 차이로 고쳐야 한다. 저장소 파일은 건드리지 않았다.

### [low/high] Diagnoser 모듈이 Breaker 모듈의 예외 클래스에 의존

- 관점: tests
- 위치: netrunner/diagnoser.py:20, netrunner/glm_baseline.py:10

CompletionError가 breaker.py에 있어서 진단기 모듈들이 Breaker 모듈을 import한다. 이번 diff로 diagnoser.py가 새로 이 의존을 가졌다. CLAUDE.md의 낮은 결합도 원칙에 어긋나므로, 예외 클래스를 contracts.py 같은 중립 위치로 옮기는 것을 권한다. 순환 import는 없다(확인함).

**검증**: 핵심 주장은 사실이다. 확신도 높음. 근거:
- netrunner/diagnoser.py:20 `from .breaker import CompletionError`, 190행이 이를 잡는다. netrunner/glm_baseline.py:10 `from .breaker import CompletionError`, 78행이 잡는다. 두 import는 base(369e7e2)에 없고 이번 diff에서 추가됐다(git diff 확인).
- CompletionError는 netrunner/breaker.py:54에 정의되어 있다. 즉 진단기 모듈이 Breaker 모듈 하나를 직접 import한다. CLAUDE.md:133의 "모듈끼리의 의존은 최소로(낮은 결합도)"와 어긋나는 것은 맞다.
- 순환 import 없음도 확인했다. breaker.py는 breaker_prompt, breaker_strategy, contracts, validate만 import하고, 이들은 diagnoser·glm_baseline·glm_client를 import하지 않는다.

다만 두 가지 보정이 필요하다.
1. "새로 의존을 가졌다"는 직접 import에 한정해야 한다. netrunner/glm_client.py:18이 base부터 `from .breaker import CompletionError`를 쓰고, diagnoser와 glm_baseline은 base부터 glm_client를 import했다(diagnoser.py:25, glm_baseline.py:13). 따라서 모듈 수준의 간접 의존은 이번 diff 이전에도 있었다. 새로 생긴 것은 직접 간선이다.
2. 이전 위치로 제안한 contracts.py는 헤더(contracts.py:1-8)에서 모듈 사이의 JSON 데이터 형식이라고 적혀 있다. 예외 클래스를 두기에는 맞지 않는다. 더 자연스러운 자리는 glm_client.py이다. 그 docstring(1-8행)이 "호출 실패는 CompletionError로 올린다"는 호출 계약을 정의하기 때문이다. 어느 쪽이든 결론(예외를 breaker.py 밖으로 빼라)은 유효하다.

결론: 관찰은 맞고 근거가 있다. 제안 위치와 "새로"라는 표현만 조정하면 된다.

### [low/high] 테스트 이름과 검증 내용이 어긋나거나 경계 사례가 빠짐

- 관점: tests
- 위치: tests/test_glm_baseline.py:101, tests/test_normal_reading.py:45, tests/test_normal_reading.py (측정·규칙 테스트 전체)

(1) test_baseline_retries_invalid_output_without_accessing_toolbox는 이제 toolbox의 record_llm_turn 호출을 검사하므로 이름과 맞지 않는다. (2) test_measure_normal_leaves_missing_values_empty는 alt_dns_ms == 0(측정 성공)을 확인하고, 실제로 None이 되는 curl 실패 경로(lookup_ms, connect_ms, total_ms가 None)는 확인하지 않는다. (3) 빠진 경로: 정상값 측정 중 예외(위 첫 항목), SLOW_PATH_MS 정확히 10ms 경계와 SLOW_DNS_MS 정확히 100ms 경계, GLM completion_error의 llm_turn 기록, GLM 기록의 trace를 ReplayDiagnoser로 재생하는 왕복 테스트, ping 주소가 없을 때 호스트 이름으로 대체되는 경로. (4) 프롬프트 문구를 부분 문자열로 확인하는 테스트는 문구가 조금만 바뀌어도 깨진다.

**검증**: 후보는 대체로 사실이다. 심각도는 낮다(테스트 품질 문제이며 런타임 오류가 아님). 항목별 확인: (1) tests/test_glm_baseline.py:101의 이름 'without_accessing_toolbox'와 달리 111-117행은 tools.record_llm_turn을 검사한다. 검사 실행(tools.call)은 118행에서 막으므로 이름을 'run_probes' 류로 고치는 편이 맞다. 불일치는 실제다. (2) tests/test_normal_reading.py:45-51은 FakeLab 기본 curl이 성공하는 값(tests/test_rule_diagnoser.py의 curl() 기본값)이라, netrunner/normal_reading.py:42-49의 curl 실패 경로(lookup/connect/total None)를 실행하지 않는다. 실제다. (3) 빠진 경로를 확인했다. referee.py:195-205의 측정 예외 처리(except Exception → None)에 대응하는 테스트가 없다. 다만 toolbox.py:93-94가 실험망 예외를 이미 거부로 바꾸므로 여기 도달하는 경로는 파싱 오류 등으로 좁다. rule_diagnoser.py:191(SLOW_DNS_MS 100), :267(SLOW_PATH_MS 10)의 >= 경계를 정확히 치는 테스트가 없다(테스트 차이는 5ms, 30ms, 499ms 등). glm_baseline.py:79과 diagnoser.py:190의 completion_error llm_turn 기록은 어떤 테스트도 outcome을 검사하지 않는다(test_glm_client.py의 이름 일치는 다른 것). GLM 산출 기록을 ReplayDiagnoser로 재생하는 왕복 테스트는 없다(test_toolbox.py의 재생 테스트는 손으로 쓴 dict만 쓴다). normal_reading.py:37-38의 호스트 이름 대체는 보조 DNS 픽스처가 답해서 실행되지 않는다. (4) test_glm_baseline.py:166-168, 183과 test_glm_diagnoser.py:130, 287-290이 프롬프트 문구를 부분 문자열로 검사하는 것은 사실이며 문구 변경에 취약하다. 설계 판단이라 심각도는 낮다. 반박 근거는 찾지 못했다. 정답·기록 파일(~/netrunner-private)은 읽지 않았고, 저장소 파일은 수정하지 않았으며, 테스트는 캐시 파일 생성을 피하려고 실행하지 않았다.

### [low/medium] GLM 프롬프트의 정상값 키와 검사 이름이 연결되지 않음

- 관점: tests
- 위치: netrunner/diagnoser.py의 GlmDiagnoser.diagnose 안 prompt 구성 (data['normal'] 주변)

normal의 키(ping_ms, dns_ms, alt_dns_ms, lookup_ms, connect_ms, total_ms)와 검사 이름(dns, alt_dns, http, ping, ping_large)의 대응이 프롬프트에 없어서 '같은 항목'이 모델에게 모호하다. 예를 들어 dns_ms는 dns 검사에, lookup_ms는 http 검사의 이름 확인에 대응한다는 설명을 한 줄 넣거나, 키를 검사 이름과 맞추는 것을 고려한다.

**검증**: 판정: 실제 문제(심각도 낮음, 프롬프트 품질 문제이고 기능 버그는 아님). 확신도 high(사실 관계), 모델 실제 혼동 여부는 추측이라 low.

근거
- netrunner/diagnoser.py:151-152는 data["normal"]에 asdict(brief.normal)을 넣고, 153-157행은 "같은 항목의 관측값"이라고만 쓴다. 키 이름(ping_ms, dns_ms, alt_dns_ms, lookup_ms, connect_ms, total_ms)은 diagnoser.py와 glm_baseline.py 어디에도 문자열로 없다(grep 확인). 검사 이름 설명은 161-165행에 따로 있고 normal 키와 짝지어 주지 않는다.
- 모호한 곳은 실제로 있다. http 검사 하나가 lookup_ms·connect_ms·total_ms 세 키에 대응한다(normal_reading.py:47). ping_large에 대응하는 정상값은 없고, ping_ms는 기본 크기 5회 평균이다(normal_reading.py:39, 44).

더 중요한 누락(후보의 제안으로는 안 막힘): 단위
- normal의 lookup_ms는 ms로 환산된다(normal_reading.py:47, round(w.lookup_s * 1000, 3)).
- 관측값은 가공 없이 모델에 간다. observation = {"check": check, **asdict(view)}(diagnoser.py:247), view.output은 원문(toolbox.py:86-108).
- curl 원문의 time_namelookup 등은 초 단위다(docker_lab.py:135의 format_string, curl의 %{time_*}는 초). 프롬프트는 normal에만 (ms)를 쓰고 관측값의 단위는 밝히지 않는다. 모델이 0.0034(초)를 3.4(ms)와 비교하면 1000배 어긋날 수 있다. dig(Query time msec)와 ping(ms)은 단위가 같아 문제없다.

제안
- 키-검사 매핑 한 줄보다 단위 명시나 curl 관측을 ms로 환산해 넣는 것이 우선이다.
- 키 개명은 NormalReading 계약(contracts.py:137-150), docs/interfaces.md:78-88, 테스트를 함께 바꿔야 해서 비용이 크다.

부수 발견(같은 종류)
- glm_baseline.py:57의 "입력에 같은 항목의 현재 관측값이 있고"는 방식 B 입력(url, symptom, curl_error, normal)에 현재 관측값이 없어 맞지 않는 문장이다.

### [low/medium] GLM 기록의 trace가 probes를 통째로 중복 저장

- 관점: tests
- 위치: netrunner/diagnoser.py:260 (result.trace = tools.probes()), netrunner/referee.py의 rec['probes'] 기록 부분

trace와 rec['probes']가 같은 원문 출력을 두 번 쓴다. 테스트도 두 값이 같음을 확인한다. GLM 라운드 기록 크기가 대략 두 배가 된다. 크기가 문제라면 trace는 probe_id, tool, args만 남기거나 referee가 probes를 쓰게 할 수 있다. 재생 경로(ReplayDiagnoser)는 trace의 tool과 args만 쓰므로 출력은 뺄 수 있다.

**검증**: 중복 저장 자체는 실제다(확신도 높음). diagnoser.py:260 `result.trace = tools.probes()`는 f822bfe에서 추가됐고, referee.py:165 `rec["probes"]`와 같은 Probe 목록을 쓴다. referee.py의 `rec["diagnosis"] = asdict(diagnosis)`가 trace를 한 번 더 저장하므로 GLM 계열(C, C-1, C-2) 기록의 원문 출력이 JSONL에 두 번 들어간다. tests/test_glm_diagnoser.py:88이 `record["diagnosis"]["trace"] == record["probes"]`를 단언한다. 방식 A와 B는 trace를 toolbox에서 채우지 않으므로 해당하지 않는다. 다만 수정 제안에는 오독이 있다. (1) ReplayDiagnoser(diagnoser.py:330-331)만 tool과 args를 쓴다. 같은 재생 모드의 ReplayRunner.from_diagnoses(lab.py:112-114)는 trace의 output을 읽어 run_probe가 p.output을 돌려주고, __main__.py:143-144에서 실제로 쓰인다. contracts.py:199의 Probe.from_dict도 output을 필수 키로 본다. 그래서 output을 빼면 재생 경로와 Probe 파싱이 깨진다. (2) docs/interfaces.md:148-158 예시와 162행은 trace에 output을 담는 것을 전제로 하고 "옛 형식과 호환"용이라고 적는다. 중복은 우연이 아니라 호환 선택일 가능성이 크다. report.py:401-402는 probes가 있는 기록에서 trace를 읽지 않으므로 새 기록의 trace는 쓰이지 않는 사본이다. (3) "기록 크기가 대략 두 배"는 측정하지 않은 추정이다(정답 기록은 읽지 않았다). 결론: 중복은 실제지만 용량 문제인지는 측정이 필요하고, output 제거 제안은 그대로 따르면 안 된다. 줄이려면 재생이 records의 trace를 쓰는지 먼저 정한 뒤 trace를 비우거나 재생 경로를 바꾸는 설계를 골라야 한다.

### [low/medium] NormalReading에 from_dict가 없어 contracts.py 기준과 어긋남

- 관점: tests
- 위치: netrunner/contracts.py:136-150 (NormalReading)

CLAUDE.md는 contracts.py의 데이터 클래스가 from_dict로 필수 키와 타입을 검사한다고 정한다. NormalReading에는 없다. 다만 RoundBrief에도 없으므로 기존 불일치이고, 지금은 기록에서 다시 읽지 않아 기능상 문제는 없다. 낮은 우선순위다.

**검증**: 확인 결과 사실 관계는 모두 맞다(confidence=high). (1) netrunner/contracts.py:136-150에 NormalReading이 있고 from_dict가 없다. (2) CLAUDE.md:51은 "contracts.py: 모듈 사이에 오가는 모든 데이터 클래스. 각 from_dict가 필수 키와 타입을 검사하고 ContractError를 낸다"라고 적는다. NormalReading은 심판이 RoundBrief에 실어 Diagnoser로 넘기므로 이 문장의 "모듈 사이에 오가는 데이터 클래스"에 해당한다. (3) RoundBrief(:154), Limits(:128), BaselineBrief, ProbeResult, ProbeView, LabResult, FaultOutcome, BreakerFeedback도 from_dict가 없고, 369e7e2 시점 파일에서도 같다(RoundBrief 등). 그러므로 기존 불일치라는 후보의 설명도 맞다. (4) 기능 영향은 없다. normal은 asdict로만 기록되고(diagnoser.py:151-152, glm_baseline.py:51-52), 기록에서 NormalReading으로 되읽는 코드가 없다. 반박 시도: contracts.py 모듈 docstring(1-8행)은 from_dict의 목적을 "다른 담당자의 모듈 출력" 검사로 적는데, NormalReading은 심판이 만든 값이라 이 목적에는 해당하지 않는다. 다만 CLAUDE.md 문장은 문자 그대로 읽어도 해석이 가능하고, 실제로 아웃바운드 타입 전체가 from_dict를 갖지 않는 패턴이라 NormalReading만의 결함으로 보기는 어렵다. 그래서 오독이라고 볼 근거는 약하다. 후보의 주장은 사실이고 우선순위는 낮다. 해결은 NormalReading에만 from_dict를 더할지, 아니면 CLAUDE.md 문장을 "수신 데이터 클래스" 기준으로 고칠지 정하는 것이다.

### [low/high] 검증 결과: ruff 통과, pytest 493 통과와 54 건너뜀(HEAD)

- 관점: tests
- 위치: /home/tori/project/NetRunner (uv run --offline ruff check, ruff format --check, pytest)

ruff check 통과, ruff format --check 75개 파일 통과, pytest 493 통과와 54 건너뜀(HEAD). 추가 확인: 추가된 Python 줄 중 99자 초과 없음, 함수 안 import 추가 없음, 순환 import 없음. 테스트 자체는 정확한 dataclass 비교와 정답 누출 검사(test_round_hides_answer)를 포함해 대체로 강하다. 기록 파일과 정답 파일은 읽지 않았다. dd9d4ed와 369e7e2는 git archive로 scratchpad 아래 임시 디렉터리에 풀어 비교했다. 확인하지 못한 것: 문서의 마감일(12월 8일에서 12월 중순으로 연기)과 측정 시간 추정은 저장소만으로는 검증할 수 없었다.

**검증**: 후보의 검증 결과 주장은 모두 재현되어 반박에 실패했다(confidence=high). 근거: (1) HEAD 기준 git status는 깨끗하고, `ruff check` "All checks passed", `ruff format --check` 75 files already formatted, pytest 493 passed / 54 skipped를 캐시 없이 다시 돌려 확인했다. (2) 추가된 Python 줄(369e7e2..HEAD diff)을 문자 수로 세면 99자 초과는 0개다. 바이트 기준 awk로 보면 한글 줄이 초과로 잡히지만 그것은 측정 오류다. (3) diff의 추가 줄 중 함수 안 import는 없다. (4) netrunner/ 모듈 import 그래프를 ast로 만들어 확인하니 순환 import는 없다. 참고 사항(후보 주장을 뒤집지는 않음): 테스트 이름은 `test_round_hides_answer`가 아니라 tests/test_judge.py:460 `test_round_hides_answer_from_diagnoser`다. 이 테스트는 brief 필드 집합과 NormalReading 필드를 정확히 비교하고 `seen[0].normal is None`을 확인하므로 "정확한 비교와 누출 검사"라는 평가는 맞다. CLAUDE.md의 주석·docstring 72자 규칙을 어기는 것으로 보이는 줄 두 개(diagnoser.py:236, 74자; glm_baseline.py:92, 87자)는 주석이나 docstring이 아니라 코드 안 문자열 인자라 규칙 위반으로 보지 않는다. 문서의 마감일과 측정 시간 추정은 저장소만으로 검증할 수 없다는 후보의 단서가 맞다.


## 반박된 후보

### [medium/medium] 정상값 기준선의 깨끗함을 확인하지 않는다(잔여 상태가 정상값에 섞일 수 있음)

- 관점: leak
- 위치: /home/tori/project/NetRunner/netrunner/referee.py:129, /home/tori/project/NetRunner/netrunner/docker_lab.py:320-326, /home/tori/project/NetRunner/netrunner/docker_lab.py:1288-1350, /home/tori/project/NetRunner/netrunner/rule_diagnoser.py:267, /home/tori/project/NetRunner/netrunner/referee.py:195-205

정상값은 health_check 뒤, inject 앞에서 잰다. 그런데 health_check는 curl이 HTTP 200을 받는지만 본다(docker_lab.py:324-326). RTT나 DNS 기준선이 깨끗하다는 근거는 직전 라운드의 reset_verified뿐이다. 강제 종료처럼 finally의 reset이 돌지 못한 실험망에서 시작한 첫 라운드는 health_check를 통과하면서 잔여 지연을 normal.ping_ms로 잡을 수 있다. 그러면 rule_diagnoser.py:267의 상대 임계값(max(averages) - normal.ping_ms >= SLOW_PATH_MS)이 같은 지연을 빼서 실제 지연 장애를 놓칠 수 있다. 측정 실패는 referee.py:202에서 예외를 삼켜 None으로만 남고, 원시 정상 출력과 실패 사유는 lab_log나 기록 어디에도 남지 않는다. 그래서 사후 검증이 불가능하다. 직접 경로(측정 순서)는 깨끗하지만, 간접 경로는 reset 완전성에 기대고 있다. 실제로 일어났는지는 확인하지 못했고 시나리오는 추론이다. 제안: 정상 측정의 원시 출력과 실패 사유를 심판 전용 기록에 남기고, 정상 RTT가 상한(실험망 평소 1ms 미만)을 넘으면 값을 무효 처리하거나 null로 둔다.

**검증**: 기준선 점검 부재는 맞고, 제시된 손상 경로(뺄셈으로 실제 지연을 놓침)는 코드상 성립하지 않는다(확신도 높음).

맞는 부분: health_check는 HTTP 200만 본다(docker_lab.py:320-326). run/match 경로(__main__.py cmd_run, run_fixed_rounds, run_method_rounds)에는 첫 라운드 전 reset이 없다. reset은 정상 확인 실패 때(referee.py:126)와 finally(referee.py:189)에만 있다. 정상값 측정 실패는 예외를 삼켜 None이 되고(referee.py:202-203), 정상 측정용 창구의 probes와 거부 기록은 rec로 복사되지 않는다(referee.py:199-205, 165-166). 원시 출력과 실패 사유가 남지 않는 것도 맞다.

성립하지 않는 부분: 정상 ping을 부풀릴 수 있는 잔여는 주로 client eth0 netem(handle 10:)이다. 이 잔여는 정상값 측정(normal_reading.py:39)과 진단 중 ping(rule_diagnoser.py:125)에 모두 걸린다. 그래서 뺄셈에서 상쇄되고, rule_diagnoser.py:267에서 놓치지 않는다. 이를 지울 수 있는 reset은 진단 뒤 finally에서만 돈다. 주입 단계 N1은 같은 root에 tc qdisc add를 쓰므로(docker_lab.py:411-425) 잔여가 있으면 실패하고 "N1 주입 실패"로 무효 기록된다(referee.py:133-134, docker_lab.py:645). 조용히 누락되는 경로는 찾지 못했다.

제안의 "실험망 평소 1ms 미만" 상한은 docs에 근거가 없다. docs/interfaces.md:79의 예시 0.4ms뿐이다.

따로 볼 만한 점(확신도 낮음): GLM 프롬프트는 정상값을 비교 기준으로 쓰라고 지시한다(diagnoser.py:151-164). 오염된 기준선이 LLM 판단을 흔들 수 있는데, 후보는 이 경로를 분석하지 않았다. 기록 보강(정상 측정 원시 출력, 실패 사유)은 별도 이슈로 나누는 것이 맞다.

### [medium/medium] C 계열 프롬프트에만 패킷 크기 힌트가 들어가 방식별 입력이 갈린다

- 관점: leak
- 위치: /home/tori/project/NetRunner/netrunner/diagnoser.py:121, /home/tori/project/NetRunner/netrunner/diagnoser.py:163, /home/tori/project/NetRunner/netrunner/diagnoser.py:173-176, /home/tori/project/NetRunner/netrunner/rule_diagnoser.py:56, /home/tori/project/NetRunner/netrunner/tools.py:81,88, /home/tori/project/NetRunner/docs/status-2026-12-01.md (남은 일 1번)

방식 C·C-1·C-2 프롬프트에만 'ping_large는 ICMP 데이터 1472바이트'와 '패킷 크기에 따른 차이를 보려면 ping과 ping_large 결과를 비교한다'는 문구가 들어 있다. 이는 MTU 블랙홀(N3)과 큐잉 지연(N4)을 가리키는 장애 유형별 힌트다. 방식 A는 같은 크기의 큰 ping을 규칙으로 항상 실행하고, 방식 B는 도구가 없다. 그래서 방식마다 얻는 힌트가 다르다. 또 ping_large는 tools.py 단일 출처 밖에서 크기 1472를 다시 적는다(CLAUDE.md '같은 값을 두 곳에 적지 않는다'). status-2026-12-01.md의 '남은 일 1번: N1 전용 힌트 빼기'는 이전 프롬프트에 장애 전용 힌트가 있었다는 뜻이다. 고정 세트는 CLAUDE.md에 최종 평가용으로 동결돼 있는데, 이 프롬프트 변경의 동기가 된 결과(11/25 고정 세트, 11/29 조합 세트)에 고정 세트가 들어 있었는지 확인해야 한다. 코드만으로 튜닝 여부를 확정할 수는 없다.

**검증**: 반박이 대체로 성립한다(confidence: 중간). 헤드라인인 '장애 유형별 힌트'와 '방식별 입력이 갈린다'가 오독이다. 확인된 사실은 다음과 같다. (1) ping_large와 1472바이트 문구는 GlmDiagnoser에만 있다(diagnoser.py:121, 163, 175-176; 후보가 적은 173-176은 실제로 175-176). (2) 방식 A는 규칙으로 큰 ping을 항상 보낸다(rule_diagnoser.py:123-125). (3) 방식 B는 도구가 없다(glm_baseline.py 프롬프트). (4) 1472가 tools.py 밖에 중복된다. diagnoser.py:121, 163은 이번 범위에서 새로 생겼고, rule_diagnoser.py:56은 369e7e2부터 있었다. CLAUDE.md의 '같은 값을 두 곳에 적지 않는다'에 비추면 경미한 실제 위반이다. (5) 고정 세트가 동기였는지는 확인된다. #119 본문은 11/24 고정 세트 측정(docs/benchmark-results-2026-11-24.md 측정 조건, 30개×5방식×3회)을 근거로 들고, 댓글은 11/25 재측정 로그의 N3 C·C-1·C-2 0/6을 근거로 든다.

반박이 성립하는 이유는 다음과 같다. 프롬프트 문구(diagnoser.py:175-176)는 MTU, 큐잉, N3, N4를 언급하지 않고 장애 이름도 없다. tools.py의 도구 목록 주석이 금지하는 '설명에 장애 원인 이름 넣기'에도 해당하지 않는다. 방식 간 차이도 의도된 것이다. status-2026-12-01.md 남은 일 1번은 '큰 ping 유지'를 명시하고, #119 댓글(2026-12-01)은 '큰 ping 추가는 유지'를 권한다. 후보는 이 '큰 ping 유지' 부분을 빼고 읽었다. 'N1 전용 힌트 빼기'를 이전에 장애 전용 힌트가 있었다는 뜻으로 읽은 것은 맞다(369e7e2 diagnoser.py:166 '정상 왕복 1ms … 경로/지연'이 f822bfe에서 빠졌다). '최종 평가용'이라는 표현은 CLAUDE.md가 아니라 docs/interfaces.md:174에 있다. CLAUDE.md의 동결 규칙은 픽스처 변경을 막고, 결과에 맞춘 튜닝 금지는 방식 A에만 명시한다. 따라서 고정 세트 튜닝 우려는 코드 결함이 아니라 프로세스 우려로만 남는다. 팀은 전체 재측정을 계획했다(status 남은 일 2번). 다만 검증은 N3 2/2, N1 0/2 수준으로 작다(#119 댓글). 정리하면 1472 단일 출처 위반만 독립된 경미한 후속 이슈로 올릴 가치가 있다.

### [medium/high] 상태 문서의 남은 일 1번 PR 번호와 상태가 HEAD와 다름

- 관점: tests
- 위치: docs/status-2026-12-01.md:9, docs/status-2026-12-01.md:15

1번 행 '(B·C 계열 프롬프트에 정상값 넣기 ...) 없음(PR #125 병합됨)'은 틀렸다. B·C 프롬프트 변경은 f822bfe이며 PR #127(6c748e7)로 병합됐다. PR #125(702b768)는 심판과 방식 A 쪽만 바꿨다. 0167512 시점에도 #127은 병합 전이었다. HEAD에서 이 항목은 끝났는데 남은 일 표에 그대로 있다. 9행의 'GLM 방식은 아직 이 값을 쓰지 않는다'도 f822bfe 이후 HEAD에서는 사실이 아니다. 문서가 dd9d4ed 기준 스냅샷이라는 점을 밝히거나 갱신해야 한다.

**검증**: 사실관계는 맞다. f822bfe(부모 2f0360b)가 diagnoser.py:151-152와 glm_baseline.py:51-52, 56에 정상값을 넣고, GlmDiagnoser 프롬프트의 N1 1ms 힌트를 뺐으며(GLM 파일에 "1ms" 0건), ping_large를 추가했다. 6c748e7이 PR #127을 병합했다. 702b768(PR #125)은 diagnoser.py와 glm_baseline.py를 건드리지 않았다(11개 파일, 심판·정규화·방식 A 쪽). 0167512는 f822bfe의 조상이 아니므로 작성 시점에 #127은 없었다. 그러나 반박이 성립한다. 문서 3행이 이미 "기준은 main dd9d4ed"라고 스냅샷 기준을 밝히고 있고, 그 기준에서 1번 행(이슈 #119, 기다리는 것 "없음(PR #125 병합됨)")과 9행("GLM 방식은 아직 이 값을 쓰지 않는다")은 맞다. 따라서 "틀렸다"와 "밝히거나 갱신해야 한다" 중 밝히는 쪽은 이미 되어 있다. 문서는 HEAD보다 뒤처졌다. 1번은 #127로 끝났고 2번(재측정)의 대기 조건도 풀렸다. 이것은 문서 오류가 아니라 스냅샷의 노후화이므로, 갱신하거나 "HEAD f822bfe/#127 반영" 주석을 3행 옆에 붙이면 된다.

### [medium/medium] 결과 문서의 측정 조건 변경 전후 구분이 아직 없음

- 관점: tests
- 위치: docs/status-2026-12-01.md 남은 일 표 5번 행. 이 범위(369e7e2..HEAD)에는 결과 문서 변경이 없음

결과 문서는 이 범위에 없어 '조건 변경 이전과 이후' 구분은 확인할 수 없다. 상태 문서는 '측정 조건(#119)'과 '이전 값은 수정 전후 비교로만 쓴다'는 원칙만 적고, 실제 바뀐 조건을 나열하지 않는다. 코드에서 확인한 변경은 (a) GLM 검사에 ping_large 추가(#119 제목의 '큰 ping'), (b) '정상 왕복 시간은 약 1ms' 힌트 제거, (c) 정상값을 프롬프트에 공개, (d) HTTP 200 문구와 빈 결론 재요청 문구 교체다. 결과 문서는 이 네 가지를 측정 전후로 구분해 적어야 한다. 5번 행의 완료 조건에 이 목록을 명시하는 것을 권한다.

**검증**: 판정: 후보의 전제 중 "실제 바뀐 조건을 나열하지 않는다"가 오독이다. 다만 권고의 취지는 맞고 목록은 더 넓어야 한다. (confidence: 사실 확인은 high, 영향 판단은 low)

1. 상태 문서는 변경을 일부 적고 있다. docs/status-2026-12-01.md:9은 방식 A의 판정 변경과 "GLM 방식은 아직 이 값을 쓰지 않는다"를 적고, :15(1번 행)은 "정상값 넣기, N1 전용 힌트 빼기, 큰 ping 유지"를 명시한다. 이 셋은 할 일로만 있고 전후 비교 목록은 없다. (d)는 상태 문서 어디에도 없다.
2. 후보의 네 항목은 코드와 맞다. diagnoser.py:121(ping_large), :151-152(normal 공개, glm_baseline.py도 동일), :173(HTTP 200 문구), :233-234(빈 결론 재요청 문구). "1ms" 힌트는 f822bfe diff에서 제거됐다. #119 제목("큰 ping을 못 쓰고 … N1 전용 힌트")이 (a)(b)를 담는다(gh issue view 119).
3. 목록이 불완전하다. rule_diagnoser.py:212과 :267은 방식 A 판정을 정상값 대비 증가량으로 바꿨다(#120). A의 전후 비교가 필요한데 네 항목에 없다. referee.py:129와 _normal_reading(:195-201)은 주입 전에 dig 2회, curl 1회, ping 5회를 실험망에 추가 실행한다(진단기 한도 밖). 이것도 전후 구분 후보다.
4. 5번 행에는 "완료 조건" 열이 없다(표 열은 순서·일·담당·이슈·기다리는 것, 상태 문서 :13-19). 목록은 행 본문이나 "기다리는 것" 칸에 넣어야 한다.
5. 결과 문서가 이 범위에 없다는 전제는 맞다. 다만 5번은 2번 재측정 뒤의 작업이라 지금의 결함이 아니라 계획의 빈칸이다.
6. 인접 사실: 1번 행의 "없음(PR #125 병합됨)"과 :9의 "GLM 미사용"은 dd9d4ed 기준으로는 맞지만, HEAD에서는 f822bfe(PR #127)가 B·C 프롬프트 변경을 들여 1번이 끝났고 :9는 낡았다.

권고: 5번 행이나 바로 아래에 (a)~(d), 방식 A 판정 기준 변경(#120), 주입 전 정상값 측정을 전후 구분 목록으로 적고, 1번 행을 PR #127 완료로 갱신한다. 정답·기록 파일(~/netrunner-private)은 열지 않았고, 읽은 파일은 저장소 소스와 상태 문서, gh issue 조회뿐이다.

### [low/high] 확인 결과: 이번 변경에서 정답과 기록의 누수 경로는 찾지 못했다

- 관점: leak
- 위치: /home/tori/project/NetRunner/netrunner/contracts.py:137-163, /home/tori/project/NetRunner/netrunner/referee.py:129-134, /home/tori/project/NetRunner/netrunner/referee.py:274-290, /home/tori/project/NetRunner/netrunner/__main__.py:202, /home/tori/project/NetRunner/netrunner/__main__.py:451, /home/tori/project/NetRunner/tests/test_normal_reading.py

결함이 아니라 확인한 항목이다. (a) RoundBrief에는 round_id, target_url, complaint, limits, normal(수치 6개)만 있다. 시나리오 ID, 장애, 주입 로그, 정답, note는 없다. (b) 정상값은 health_check 뒤, inject 앞에서 잰다. test_normal_reading.py가 이 순서를 확인한다. (c) feedback_for는 normal, llm_turns, trace를 읽지 않는다. BreakerFeedback에 새 필드가 없다. (d) 정상 측정의 검사는 진단기 창구와 따로 만들어져 진단기의 한도와 probes 기록에 들어가지 않는다. (e) replay 경로는 measure_normal이 꺼져 있고(__main__.py:202, 451), cmd_run은 replay와 다른 진단기를 함께 쓰지 못하게 막는다. 라이브 측정과 저장 재생이 섞이지 않는다. (f) llm_turns의 현재 기록 값은 고정 문구, 표준 라벨, 검사 번호뿐이다. 정답과 GLM 원문은 기록되지 않는다. 다만 위 1, 3, 4번의 간접 경로는 남아 있다.

**검증**: 후보의 결론(누수 경로 없음)은 대부분 맞지만, (e)의 근거가 오독이라 후보를 그대로 인정할 수 없습니다. (e)는 replay 경로에서 measure_normal이 꺼져 있다고 하지만, __main__.py:202은 `measure_normal=probes_from_lab`이고 PROBES_FROM_LAB은 docker만 포함합니다(__main__.py:70). `run`의 --impl 기본값은 docker이고(__main__.py:484), --diagnoser를 주지 않으면 replay입니다(__main__.py:180). 따라서 CLAUDE.md의 `run --impl docker --repeat 3` 경로에서는 정상값을 실험망에서 실제로 잽니다. 꺼지는 것은 저장 출력을 재생하는 ReplayRunner 경로(mock)뿐입니다(referee.py:197, __main__.py:206). 확인한 나머지는 맞습니다. RoundBrief 필드는 6개뿐입니다(contracts.py:153-161). 정상값은 health_check 뒤, inject 앞에서 잽니다(referee.py:125-133, tests/test_normal_reading.py:113-126). feedback_for는 normal, llm_turns, trace를 읽지 않습니다(referee.py:274-292). 정상값 창구는 진단기와 별도 인스턴스입니다(referee.py:199, normal_reading.py:18). llm_turns 값은 고정 문구, 표준 라벨, 검사 번호뿐입니다(diagnoser.py:191-246, glm_baseline.py의 _parse_findings는 고정 오류 문구와 표준 라벨만 씀). 다만 (f)를 넓게 읽으면 틀립니다. 이번 변경 밖의 referee.py:159-160 invalid_reason에 CompletionError 문구(opencode 오류 본문, glm_client.py:73-74, 112-121)가 들어가 Breaker 피드백으로 넘어갑니다. 정답 값은 아니지만 "원문 미기록"은 llm_turns에만 해당합니다. 이 판정은 후보 문구에 대한 것이고, 누수 경로가 있다는 주장은 아닙니다. 저장소 파일은 수정하지 않았고 ~/netrunner-private는 읽지 않았습니다.

### [low/high] 방식 A 임계값을 정상값 기준으로 바꾼 근거로 #120이 인용됐으나 #120은 문서 한계로 닫힘

- 관점: diag
- 위치: netrunner/rule_diagnoser.py:47-50, 212, 267; 커밋 702b768 메시지

702b768 메시지는 '#120' 때문에 임계를 정상값 차이로 바꿨다고 적는다. 그런데 #120은 2026-11-30 김승범 정정 댓글로 '코드 수정은 필요 없다, 결과 문서에 한 줄만 남긴다'로 범위가 줄어 닫혔다. 실제 근거는 #119 김세중 결정 댓글(방식 A는 정상값 기준)이다. 정상값이 없으면 기존 절대 임계와 같아 동작 회귀는 확인하지 못했다. CLAUDE.md의 '고정 세트 결과에 맞춰 고치지 않는다'와 #68 동결 규칙을 생각하면, 근거 이슈를 #119로 정정하는 편이 맞다.

**검증**: 후보의 핵심 전제(#120이 닫혔다)가 틀렸고, 회귀 주장도 코드와 테스트가 반박한다. 좁혀 남는 것은 낮은 심각도의 추적성 메모뿐이다.

1. "#120은 닫혔다"는 사실이 아니다. `gh api repos/Se-joong-Kim/NetRunner/issues/120`은 state "open", closed_at null을 준다. 2026-11-30 김승범 정정 댓글은 범위를 문서 한 줄로 줄이고 "코드 수정은 필요 없습니다"라고 했지만, 이슈는 열려 있다.
2. 커밋 702b768 본문이 "(#120)"을 인용한 것은 맞다(commit message 방식 A 항목). 다만 결정 근거는 #119 김세중 댓글(2026-12-01 04:15Z)이다. 이 댓글이 A를 "정상값보다 얼마나 늘었는가"로 판정한다고 결정하고 #120을 곁들여 언급한다. 저장소도 #119를 근거로 쓴다(CLAUDE.md:63, docs/interfaces.md:87). 따라서 "실제 근거는 #119"는 맞지만, 그 전제인 "#120이 닫혔다"는 틀렸다.
3. 인용 줄은 맞다. rule_diagnoser.py:47-51(상수), 212(DNS 이름 확인), 267(경로 평균)이 해당 내용이다.
4. "정상값이 없으면 동작 회귀를 확인하지 못했다"는 틀렸다. NormalReading 필드 기본값은 None(contracts.py:145-148)이고 규칙은 `or 0`으로 읽는다. 그러면 구 코드 369e7e2:332(`>= SLOW_PATH_MS`)와 369e7e2:279(`< SLOW_DNS_MS`)와 같아진다. tests/test_normal_reading.py:157-158의 `test_rules_without_a_normal_reading_keep_the_absolute_threshold`가 이 경우를 직접 검사한다.
5. "고정 세트 규칙과 #68 동결 규칙" 근거는 뒷받침되지 않는다. #119 댓글은 실험망 상수 의존을 줄이려는 결정이고 고정 세트 결과에 맞춘 조정이라는 근거는 없다. 이미 잰 결과를 다시 재는 계획도 #119에 있다.

남는 것: 702b768 본문의 "(#120)" 인용은 #120의 현재 범위(문서 한계, 코드 수정 불필요)와 맞지 않는다. 근거를 #119로 바꿔 적는 것은 맞는 정리 방향이지만, 커밋은 강제 푸시 금지라 고칠 수 없으므로 #119 댓글이나 결과 문서에 한 줄 남기는 방식이 맞다. 심각도는 낮다. 확신도 높음: 이슈 상태는 gh api로, 테스트와 줄 번호는 파일을 직접 열어 확인했다. 정답·기록 파일은 읽지 않았다.

### [low/high] 진단기가 Breaker 모듈의 예외 타입을 가져다 써서 진단기가 Breaker 모듈에 묶임

- 관점: diag
- 위치: netrunner/diagnoser.py:20, netrunner/glm_baseline.py:10

CompletionError는 breaker.py에 있고, diagnoser와 glm_baseline이 이번에 import를 추가했다. 순환은 없다(breaker.py는 diagnoser를 import하지 않음). 그래도 낮은 결합도 기준에는 어긋난다. 예외를 glm_client나 contracts 같은 중립 모듈로 옮긴다.

**검증**: confidence=high. 사실 부분은 맞다. diagnoser.py:20과 glm_baseline.py:10에 `from .breaker import CompletionError`가 있고, 둘 다 369e7e2 이후 추가된 줄이다. 그러나 "이번에 진단기가 Breaker 모듈에 묶였다"는 전제가 틀리다. diagnoser.py:25와 glm_baseline.py:14가 이미 glm_client를 import하고, glm_client.py:18이 breaker의 CompletionError를 import한다. glm_client.py는 이 범위에서 바뀌지 않았다. 따라서 진단기에서 breaker 모듈로 가는 의존은 직접 import가 생기기 전에도 모듈 그래프에 있었고, 이번 변경은 직접 간선 하나만 더했다. breaker 쪽 체인(breaker, breaker_strategy, breaker_prompt, validate, faults)에는 import 시점 파일 I/O가 없어 실행 비용도 없다. 제안한 이동처도 맞지 않는다. glm_client는 중립 모듈이 아니다. opencode 전용 클라이언트이며 예외를 실제로 던지는 곳이다. breaker.py는 glm_client를 import하지 않고 complete를 인자로 받으므로, 예외를 glm_client에 두면 breaker가 opencode 클라이언트에 의존하게 되어 방향이 나빠진다. contracts.py(이미 ContractError를 가짐)로 옮기는 것은 가능하지만, 테스트 7개 파일의 import를 바꾸거나 breaker에서 재노출해야 하는 정리 작업이다. CLAUDE.md도 예외의 위치를 정하지 않는다. 결론: 결함이 아니라 잡음 수준의 스타일 제안이다. 근거 파일은 diagnoser.py:20,25, glm_baseline.py:10,14, glm_client.py:18이다.

### [low/medium] 방식 B는 정상값을 받지만 비교할 현재 관측값이 없어 해당 지시 문장이 빈말이 됨

- 관점: diag
- 위치: netrunner/glm_baseline.py:51-58

B 입력에는 curl 오류 한 줄(수치 없음)만 있다. '같은 항목의 현재 관측값이 있고 정상값과 크게 다르면 차이를 근거로 쓴다'는 B에 적용할 관측이 없다. 해롭지는 않으나 모델이 정상 수치에 기대게 만들 수 있다. B 문장은 '관측 없이 정상값만 있으면 판단하지 않는다'처럼 짧게 쓰는 편이 낫다.

**검증**: 반박(확신 높음). 전제인 "B 입력에는 수치가 없다"가 틀렸다. B의 curl_error는 referee.py:207-222의 _baseline_curl_error가 curl 출력에서 `^curl: \(\d+\) ` 줄을 그대로 골라 넣은 한 줄이고, curl의 연결 실패·시간 초과 문구에는 시간이 든다. 이 머신(curl 8.18)에서 닫힌 포트 127.0.0.1:1을 찔러 보면 `curl: (7) Failed to connect to 127.0.0.1 port 1 after 0 ms: Could not connect to server`가 나온다(정상 기록 없이 확인한 로컬 명령). 따라서 B에도 정상값(normal.connect_ms, total_ms)과 같은 항목을 비교할 관측이 들어올 수 있고, glm_baseline.py:57의 조건문이 항상 빈말인 것은 아니다. 관측이 없는 경우(curl_error가 None, "HTTP 5xx", 이름 확인 오류 등)에는 조건이 성립하지 않아 그 문장이 쓰이지 않는 것은 맞다. 해악 주장도 약하다. glm_baseline.py:58이 바로 이어서 "정상값만으로 장애를 판단하지 않는다"를 적고 있어 정상 수치에 기대게 만드는 위험은 이미 막혀 있다. 57행 문장은 tests/test_glm_baseline.py:183이 문구째 고정하고 있어 의도된 문장이다. 제안한 "관측 없이 정상값만 있으면 판단하지 않는다"는 58행과 거의 같은 내용이라 새로 넣을 이유가 적다. 정리 여지는 있으나 결함으로 볼 근거는 없다.

### [low/low] 이전 라운드의 잔존 장애가 정상값에 섞여도 걸러지지 않을 수 있음(추정)

- 관점: diag
- 위치: netrunner/referee.py:124-129 (정상 확인은 health_check만)

reset 검증은 health_check로만 한다. 이전 라운드의 tc 규칙이 남으면 정상값이 이미 느려진 값으로 들어가 다음 라운드의 기준이 된다. 정상값 범위 검사나 기록 표시가 없다. 실험망 쪽에서 확인이 필요하다.

**검증**: 후보의 전제("reset 검증은 health_check로만 한다")가 코드와 다르다. confidence=high.
- 라운드 끝 복구 검증은 reset_ok와 after_ok를 합친다(referee.py:189-191). reset_ok는 netem 10:, netem 20:, tbf 30:, iptables -F 등 각 삭제 명령의 exit code를 모두 본다(docker_lab.py:1288-1357). health_check만 보는 것은 after_ok뿐이다.
- 이전 라운드의 잔존 장애는 같은 실행 안에서 reset_verified가 False면 매치와 반복을 멈추게 되어 있어 다음 라운드로 넘어가지 않는다(referee.py:258, __main__.py:146, 167, 211, 461).
- 정상값은 라운드마다 새로 잰다(referee.py:129, normal_reading.py). 이전 라운드 값이 다음 라운드의 기준으로 이어지는 구조가 없으므로 "다음 라운드의 기준이 된다"도 맞지 않는다.
- 좁게 남는 잔여 위험은 있다(confidence=medium). 정상 확인(referee.py:124-129)은 health_check로만 보며, 126행의 사전 reset 결과를 버린다. 강제 종료 등으로 finally가 돌지 못한 뒤 새 실행의 첫 라운드에서는 tc가 남아도 HTTP 200으로 통과해 정상값이 부풀 수 있다. run 경로에는 시작 시 깨끗한 상태 확인이 없고 lab-check만 있다(__main__.py:279). 다만 그 라운드에서 같은 종류의 주입은 add가 실패해 무효가 되고, 다른 종류면 finally reset이 정리한다. 정상값에 범위 검사나 오염 표시가 없는 점은 맞다. 이 잔여 위험은 실험망 쪽 시작 점검이나 기록 표시로 따로 다룰 만한 작은 항목이다.

### [low/high] 문제 없음 확인: 방식 A 리팩터링(probe_output 이동)은 동작이 같음

- 관점: diag
- 위치: netrunner/probe_output.py, netrunner/rule_diagnoser.py

dig·curl·ping 정규식과 CurlView·PingView 필드는 이전과 같다. CurlView에 total_s(기본 0.0)가 추가됐을 뿐이다. 외부 import 깨짐 없음. 관련 테스트 230개(test_normal_reading, test_glm_diagnoser, test_glm_baseline, test_rule_diagnoser, test_methods, test_judge)가 통과했다. 정상값이 없으면 모든 임계 비교가 `or 0`으로 이전과 같다. N1 최소 지연 20ms(faults.py:163)와 D4 최소 100ms(faults.py:126)는 임계와 경계가 겹치지 않는다(dig +time=2에서 시간 초과하는 경로는 지연이 2초 이상이라 차감 후에도 임계를 넘는다). 신호(signals)는 쓰지 않는다. 고정 세트 결과에 맞춘 흔적은 보이지 않는다.

**검증**: 후보는 결함이 아니라 "문제 없음" 확인이고, 직접 열어 반박하지 못했다. 주장은 맞다(confidence=high).
- 이동은 동작 동일: probe_output.py:50-86의 read_dig·read_curl·read_ping 정규식과 필드가 삭제된 rule_diagnoser.py 원본과 같다. 달라진 것은 CurlView.total_s(probe_output.py:33, 기본 0.0, :77 time_total 읽기)와 독스트링뿐이다.
- 외부 import 안 깨짐: DigView·CurlView·PingView를 import하는 곳은 없다. __main__.py:37과 테스트는 RuleDiagnoser만 가져온다.
- 정상값이 없으면 기존과 같다: normal = brief.normal or NormalReading()(rule_diagnoser.py:128)이고, 임계 비교는 rule_diagnoser.py:212, :267에서 `or 0`으로 차감하므로 0을 빼는 것과 같다.
- 경계: N1 최소 20ms(faults.py:163) - SLOW_PATH_MS 10 - 정상 RTT(<1ms)로 겹치지 않는다. D4 시간 초과 경로는 docker_lab.py:113의 `dig +time=2 +tries=1`에서 지연 약 2초 이상일 때만 나므로, 정상 이름 확인 차감(수 ms)이 판정을 바꾸지 않는다(D4 최소 100ms는 faults.py:126).
- 신호 미사용: rule_diagnoser.py에서 FAULTS는 stage·cause만 읽는다(:81).
- 고정 세트 맞춤 흔적은 없다: SLOW_DNS_MS=100과 SLOW_PATH_MS=10은 그대로이고, 변경 근거는 #119의 정상값 도입이다. #119 본문은 GLM 방식 문제만 다룬다.
- 확인: 테스트 6개 파일(test_rule_diagnoser, test_normal_reading, test_methods, test_glm_baseline, test_glm_diagnoser, test_judge) 230 passed. ruff check 통과, ruff format --check 55 files 통과(.venv의 ruff·pytest를 캐시 없이 실행, 저장소 파일 변경 없음).
잔여 주의(반박 아님, confidence=low): 정상값이 5회 평균 한 번이라 정상 측정 중 10ms 이상 튀면 N1(20ms) 판정이 빗나갈 수 있다. 현재 정상 RTT에서는 해당 없다. 방식 A 결과가 바뀌므로 고정 세트 재측정이 필요하다는 점은 docs/status-2026-12-01.md:25와 같다. 코드 결함은 아니다.

### [low/high] 문제 없음 확인: GLM 응답 기록의 내용과 권한, JSON 경계, 큰 ping 인자

- 관점: diag
- 위치: netrunner/diagnoser.py:186-260, netrunner/toolbox.py:70-76, netrunner/referee.py:264-271, netrunner/diagnosis_response.py, netrunner/tools.py:81, 88, 151

llm_turns에는 고정 문구(reason), 검사 이름, probe_id, 표준 라벨, 미지 라벨 개수만 있고 응답 원문은 없다. ContractError 메시지는 모두 고정 문구이고 Finding.from_dict 오류는 감싸서 다시 던진다. 기록은 referee._append -> open_private/ensure_private_dir를 거쳐 700/600이고 새 파일 쓰기 경로는 없다. 잘못된 JSON 형태({"findings":[5]}, [null], [[1]], ["x"], evidence [5])는 직접 확인했고 모두 ContractError로 떨어져 재요청 경로를 탄다. ping_large의 size 1472와 count 5는 tools.py 허용 범위(size 0~1472, count 1~10) 안이고, ping이 offered일 때만 제공된다.

**검증**: 후보의 "문제 없음" 결론은 대부분 맞고, 결함 보고가 아니므로 real=false다. 직접 실행과 읽기로 확인한 내용: (1) llm_turns에는 고정 문구, 검사 이름, probe_id, 표준 라벨, 미지 라벨 개수만 있고 응답 원문은 없다(diagnoser.py:191, 196, 217-221, 246; glm_baseline.py:79, 84, 91-93). 가짜 응답으로 diagnose를 돌려 확인했다. ContractError 메시지는 diagnoser.py:272-289에서 고정 문구로 감싸져 값의 repr이 빠진다. (2) 기록 쓰기는 referee.py:268-271 한 곳이고 records.py:24-58이 700/600을 맞춘다. diff에 새 open/write 줄은 없다. (3) {"findings":[5]}, [null], [[1]], ["x"], evidence [5]는 모두 ContractError로 나와 재요청 경로를 탄다(직접 실행). (4) ping_large size 1472는 tools.py:81 범위 안이고, diagnoser.py:127-128과 142에 따라 ping이 가능할 때만 제공된다.
정정할 부분: ping_large에 count 5는 없다. diagnoser.py:121은 size만 주므로 count는 기본값 4다(docker_lab.py:79). count 5는 normal_reading.py:19, 39의 정상값 측정용이며 GLM에는 주지 않는다. 범위 안이라 결함은 아니다. "모두 ContractError"도 과하다. 깊이 10만 단계 중첩 JSON은 RecursionError가 나서 except ContractError를 빠져나가고, 재요청 없이 referee.py:159-160에서 INVALID가 된다. 값 노출이나 정상화에는 영향이 없어 낮은 심각도다. referee.py:67-68 주석은 모든 키를 처음에 둔다고 하지만 llm_turns는 조건부(167-168)라 어긋난다. 현재 읽는 코드는 없다.
diff 밖 참고(기존 코드): glm_client.py:73-74의 종료 코드 실패 문구(최대 300자, opencode 오류 이벤트나 stderr)가 CompletionError를 거쳐 referee.py:159-160에서 invalid_reason이 되고, referee.py:284 feedback_for를 통해 breaker_prompt.py:90의 Breaker 프롬프트로 들어간다. 응답 원문은 아니지만 Diagnoser 쪽 오류 문자열이 Breaker에 가므로 권한 설계를 확인할 대상이다.
신뢰도: 높음(직접 실행으로 확인한 항목). 중간(RecursionError의 실제 빈도와 opencode 실패 문구의 내용은 추정).

### [low/medium] B 방식에 주는 정상값은 비교할 관측값이 없음

- 관점: tests
- 위치: netrunner/glm_baseline.py:47-60 (입력 data와 prompt)

B 입력은 url, symptom, curl_error뿐이라 시간 관측값이 없다. 따라서 프롬프트의 '입력에 같은 항목의 현재 관측값이 있고 정상값과 크게 다르면' 조건은 B에서 항상 거짓이다. 값은 보내지만 쓸 수 없다. 상태 문서는 B·C 프롬프트에 정상값을 넣는다고 적었으므로, B에도 넣는 것이 의도인지 확인이 필요하다. 의도라면 이 제약을 문서에 적는다.

**검증**: confidence: high. 후보의 전제인 "방식 B 입력에는 시간 관측값이 없어 조건이 항상 거짓"이 틀렸다. (1) netrunner/referee.py:207-222 `_baseline_curl_error`는 curl 출력의 첫 `curl: (N) ...` 줄을 300자까지 그대로 B의 `curl_error`로 넘긴다. (2) netrunner/docker_lab.py:217-218은 curl에 `--max-time 5`를 붙이고, 실행 출력은 stdout과 stderr를 합친다(예: docker_lab.py:82, 105, 116). 그러면 시간 초과 증상에서 curl_error는 "timed out after N milliseconds" 형태가 되며, tests/test_rule_diagnoser.py:241, 410의 픽스처가 같은 형식이다. 이 값은 normal.lookup_ms, connect_ms, total_ms와 같은 항목의 현재 시간 관측값이므로 netrunner/glm_baseline.py:57의 조건은 B에서도 참이 될 수 있다. 다만 5초 상한이라 측정치보다 제한 시간에 가까워, 이 비교가 유효한지는 모델 판단에 맡겨진다. 의도 질문은 문서와 테스트로 답이 있다. docs/status-2026-12-01.md:15(남은 일 1번 "B·C 계열 프롬프트에 정상값 넣기", #119)과 tests/test_glm_baseline.py:172-183(B 프롬프트의 조건 문장을 검사)이 의도적 설계임을 보여준다. 남는 실질적 사항은 문서화다. docs/interfaces.md:87은 다섯 방식이 같은 값으로 "판단할 수 있게" 한다고 적지만, HTTP 5xx나 연결 거부처럼 시간이 없는 curl_error에서는 B가 비교할 값이 없다. 이 한계를 적으면 되는 낮은 심각도의 문서 보완 항목이며, 현재 주장처럼 "항상 거짓이라 값이 무의미하다"는 결함은 아니다.
