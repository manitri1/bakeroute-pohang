---
id: SPEC-WEB-001
version: 0.1.0
status: draft
created: 2026-07-09
updated: 2026-07-09
author: "BakeRoute Team"
priority: high
lifecycle_level: spec-first
---

# SPEC-WEB-001: 수용 기준 (acceptance.md)

## 1. 테스트 시나리오 (Given-When-Then)

### Scenario 1 — 정상 흐름: 스팟 선택 → 동선 추천 → 다국어 탭 표시 (R1, R2, R3)

```
Given 사용자가 (traveler) 화면에서 tourist_spot, corridor_id, time_of_day, spot_lat, spot_lon을 입력하고
      백엔드 POST /api/routes/recommend가 recommended_stops 2건을 포함한 route를 정상 응답하며
      이어서 POST /api/routes/localize가 ko/en/ja 3개 언어의 summary/sns_caption을 정상 응답한다
When  사용자가 폼을 제출하면
Then  화면에는 recommended_stops 각 항목이 RouteCard로 렌더링되어 store_id/name/eta_walk_min/reason/theme_match가 모두 표시되고
      LanguageTabs에 ko/en/ja 탭이 모두 노출되며
      각 탭을 클릭하면 해당 언어의 summary/sns_caption으로 내용이 전환된다
```

### Scenario 2 — 로딩 상태 및 중복 제출 방지 (R5)

```
Given 사용자가 유효한 폼 값을 입력했다
When  제출 버튼을 클릭해 recommend/localize 호출이 진행 중인 상태에서 제출 버튼을 다시 클릭하면
Then  두 번째 클릭은 무시되어야 하며(버튼 disabled 상태)
      로딩 인디케이터가 화면에 표시되고
      recommend API가 정확히 1회만 호출되어야 한다(중복 호출 없음)
```

### Scenario 3 — API 미포함 정보 임의 표시 금지 (R4, 회귀 방지)

```
Given RouteRecommendationResponse/LocalizeResponse 응답에 영업시간/메뉴 등의 필드가 존재하지 않는다
When  RouteCard/LanguageTabs가 렌더링되면
Then  화면 어디에도 API 응답에 없는 매장 정보(영업시간, 메뉴 등)가 하드코딩되거나 임의 생성되어 표시되지 않는다
```

## 2. 품질 게이트

- Vitest + React Testing Library 커버리지: 신규 컴포넌트 80%+ (`tech.md` §4).
- ESLint 0건, `tsc --noEmit` 0 에러(`lsp-baseline.json` 기준 회귀 없음).
- Scenario 1의 recommend→localize 체이닝은 최소 1개 이상의 통합 테스트(mock fetch 기반)로 검증되어야 한다.

## 3. Definition of Done

- [ ] R1~R5 EARS 요구사항 모두 구현 및 테스트 통과
- [ ] `apps/web` 스캐폴딩(`layout.tsx`, `next.config.ts` rewrites, `lib/providers.tsx`, `lib/api-client.ts`) 생성 완료
- [ ] `apps/web/app/(traveler)/page.tsx`, `apps/web/components/RouteCard.tsx`, `apps/web/components/LanguageTabs.tsx` 신규 생성
- [ ] `apps/api`(백엔드) 코드는 변경되지 않았음을 확인(DDD PRESERVE)
- [ ] 로컬에서 `apps/api`를 `uvicorn main:app --reload`로, `apps/web`을 `next dev`로 각각 실행한 후, 브라우저(`http://localhost:3000`)에서 스팟 선택 → 동선 카드 → 언어 탭 전환까지 수동으로 확인 가능
- [ ] Vitest/ESLint/타입체크 품질 게이트 통과

---

## HISTORY

- 2026-07-09: 최초 작성
