# SPEC-LOCALE-001 인수 기준 (Acceptance Criteria)

> 참조: `refs/bakeroute_phase_02.md` §3 I/O 스키마, `SPEC-ROUTE-001/acceptance.md`(상위 파이프라인 연계)

## 1. 테스트 시나리오 (Given-When-Then)

### 시나리오 1 — 3개 언어 정상 로컬라이즈 (Normal Case)

```
Given SPEC-ROUTE-001의 출력인 route_json(origin="스페이스워크", recommended_stops=[{store_id: "STORE_014", name: "영일대 브레드하우스", eta_walk_min: 6, reason: "...", theme_match: ["sea view", "local bakery"]}], route_summary="...")이 준비되어 있고,
      brand_tone이 "warm & inviting"으로 지정되어 있을 때
When  target_language를 ko, en, ja 각각으로 지정하여 POST /api/routes/localize를 3회(또는 병렬 1회) 호출하면
Then  각 언어별 응답은 phase_2_status "success"를 반환하고,
      localized_route.summary는 2~3문장의 1문단으로 구성되며 eta_walk_min=6, store명 "영일대 브레드하우스"가 원본 값 그대로 유지되고,
      localized_route.sns_caption은 한국어/일본어 기준 15자 내외, 영어 기준 8단어 내외로 생성된다.
```

### 시나리오 2 — route_json에 없는 정보 생성 금지 검증 (Integrity Case)

```
Given route_json에 STORE_014(영일대 브레드하우스, eta_walk_min=6)만 포함되어 있을 때
When  ko/en/ja 각 언어로 로컬라이즈 요청을 수행하면
Then  응답 summary/sns_caption 어디에도 STORE_014 외의 매장명이 등장하지 않으며,
      eta_walk_min 값이 6이 아닌 다른 숫자로 왜곡되어 표현되지 않고,
      "최고", "무조건", "100% 만족" 등 과장 광고 표현이 포함되지 않는다.
```

### 시나리오 3 — 업종별 테마 태그 정규화 (business_type 반영 Case)

```
Given recommended_stops 중 하나가 category="bookstore"이고 theme_match에 "indie bookstore", "book cafe" 태그를 포함할 때
When  로컬라이즈 요청을 수행하면
Then  localized_route.theme_tags에는 해당 업종과 무관한 태그(예: cafe 전용 태그)가 임의로 추가되지 않고,
      원본 theme_match에 있던 서점 특화 태그가 대상 언어로 정규화되어 유지된다.
```

## 2. 언어별 어투 관례 검증 기준

| 언어 | 관례 | 검증 방법 |
| --- | --- | --- |
| 한국어(ko) | 존댓말 (합니다/입니다체) | 반말 어미(-야, -어, -지) 미검출 확인 (정규식/키워드 체크) |
| 영어(en) | 친근한 2인칭(you 기반) | 3인칭 격식체 과다 사용 여부 확인, "you"/"your" 포함 여부 |
| 일본어(ja) | 정중체 (です・ます) | 반말체(だ・である) 미검출 확인 |

## 3. 성능 및 처리 기준

- ko/en/ja 3개 언어는 `asyncio.gather` 기반 병렬 처리로 동시 생성되어야 하며, 순차 처리 대비 지연 단축이 확인되어야 한다.
- 동일 `corridor_id` + 매장 조합 재요청 시 캐시(Postgres/Redis)에서 응답하여 LLM 재호출을 생략해야 한다(캐시 히트 테스트).

## 4. 품질 게이트 (Quality Gates)

| 항목 | 기준 | 검증 방법 |
| --- | --- | --- |
| 할루시네이션 방지 검증 | 시나리오 2 100% 통과 | pytest 통합 테스트 (route_json 대조 검증) |
| 언어별 어투 관례 준수 | 시나리오 1, 어투 검증표 100% 통과 | pytest 통합 테스트 + 키워드/정규식 검증 |
| SNS 캡션 길이 제한 | ko/ja 15자 내외, en 8단어 내외 | pytest 단위 테스트 (길이 계산 함수) |
| 업종별 태그 정규화 | 시나리오 3 100% 통과 | pytest 통합 테스트 |
| SPEC-ROUTE-001 계약 일치 | route_json 입력 스키마 100% 일치 | 계약 테스트(contract test) |
| 캐싱 동작 | 캐시 히트 시 LLM 미호출 확인 | pytest (mock LLM 호출 카운트 검증) |

## 5. Definition of Done

- [ ] 시나리오 1~3 모두 pytest로 자동화되어 통과
- [ ] ko/en/ja 3개 언어 병렬 처리(`asyncio.gather`) 구현 및 성능 확인
- [ ] SPEC-ROUTE-001 출력 스키마와의 계약 테스트 통과
- [ ] 캐싱 전략(Postgres 캐시 테이블 또는 Redis) 구현 및 캐시 히트 테스트 통과
- [ ] ruff/black 린트 통과
