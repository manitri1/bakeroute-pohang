# SPEC-ROUTE-001 인수 기준 (Acceptance Criteria)

> 참조: `refs/bakeroute_phase_01.md` §3 I/O 스키마

## 1. 테스트 시나리오 (Given-When-Then)

### 시나리오 1 — 정상 추천 흐름 (Normal Case)

```
Given 관광 스팟 "스페이스워크"와 corridor_id "CORRIDOR_01_SPACEWALK_YEONGILDAE"가 지정되고,
      해당 회랑 내 반경 검색 결과로 closed=false인 카페/베이커리/독립서점 후보 매장이 3개 이상 존재하며,
      각 후보 매장에 score_breakdown(proximity, dwell_fit, category_diversity, travel_friction, review_quality)이 계산되어 있을 때
When  사용자가 time_of_day "14:30", theme_preference ["sea view", "local bakery"]로 POST /api/routes/recommend를 호출하면
Then  응답은 phase_1_status "success"를 반환하고,
      route.recommended_stops[] 각 항목은 ranked_candidate_stores에 존재하는 store_id만 포함하며,
      각 reason은 해당 매장의 score_breakdown 중 실제 기여도가 높은 요소(예: proximity=0.9, travel_friction=0.85)만 언급하고,
      응답 JSON에 corridor_id "CORRIDOR_01_SPACEWALK_YEONGILDAE"가 최상위 필드로 포함된다.
```

### 시나리오 2 — 영업 종료 매장 제외 (Edge Case)

```
Given 반경 검색 결과 후보 매장 중 1개 이상이 closed=true 상태일 때
When  사용자가 POST /api/routes/recommend를 호출하면
Then  closed=true인 매장은 route.recommended_stops[]에 절대 포함되지 않으며,
      나머지 closed=false 매장만으로 스코어링 및 추천 사유 생성이 정상 수행된다.
```

### 시나리오 3 — 할루시네이션 방지 검증 (Security/Integrity Case)

```
Given ranked_candidate_stores 배열에 STORE_014, STORE_022 두 개 매장만 존재할 때
When  LLM이 추천 사유(reason)를 생성하면
Then  응답에 STORE_014, STORE_022 이외의 store_id나 매장명이 등장하지 않으며,
      각 매장의 reason에는 score_breakdown 상 실제 값이 낮은 요소(예: review_quality=0.3)를 "리뷰가 좋아서"와 같이 왜곡하여 언급하지 않는다.
```

### 시나리오 4 — corridor_id 누락 방어 (Data Integrity Case)

```
Given store 레코드 중 하나가 corridor_id에 소속되어 있지 않을 때
When  해당 store가 candidate_stores 조회 결과에 포함되면
Then  시스템은 corridor_id 미소속 매장을 추천 후보에서 제외하거나 검증 오류를 반환하며,
      정상 응답의 모든 recommended_stops는 요청된 corridor_id와 일관된 매장만 포함한다.
```

## 2. 성능 기준

- 동선 추천 API(`POST /api/routes/recommend`) 응답 시간: **3초 이내** (스코어링 결정론적 코드 + LLM 사유 생성 호출 포함)
- 스코어링 로직(`services/scoring.py`)은 LLM 호출과 독립적으로 실행되며, 동일 입력에 대해 100ms 이내 응답(로컬 벤치마크 기준)을 목표로 한다.

## 3. 품질 게이트 (Quality Gates)

| 항목 | 기준 | 검증 방법 |
| --- | --- | --- |
| 스코어링 로직 테스트 커버리지 | 90% 이상 | pytest + coverage 리포트 |
| 할루시네이션 방지 검증 | 시나리오 3 100% 통과 | pytest 통합 테스트 (candidate_stores 대조 검증) |
| corridor_id 일관성 | 시나리오 4 100% 통과 | pytest 통합 테스트 |
| closed 매장 필터링 | 시나리오 2 100% 통과 | pytest 단위 테스트 |
| API 응답 스키마 | Pydantic 모델 검증 통과 | FastAPI 자동 스키마 검증 + pytest |
| 린트/포맷 | ruff/black 경고 0건 | CI 파이프라인 |

## 4. Definition of Done

- [ ] 시나리오 1~4 모두 pytest로 자동화되어 통과
- [ ] `services/scoring.py` 커버리지 90% 이상 달성
- [ ] `POST /api/routes/recommend` 응답이 SPEC-LOCALE-001이 기대하는 `route_json` 스키마와 정확히 일치함을 계약 테스트로 확인
- [ ] 3초 이내 응답 시간 로컬 벤치마크 확인
- [ ] ruff/black 린트 통과
