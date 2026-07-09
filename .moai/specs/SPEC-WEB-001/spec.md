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

# SPEC-WEB-001: 여행객 동선 화면 (Traveler Route UI)

> 근거 문서: `.moai/project/structure.md` §2(디렉토리 구조 제안: `apps/web`, `RouteCard`/`LanguageTabs` 컴포넌트) §3.1~3.2, `.moai/project/tech.md`(Frontend 스택), `.moai/project/product.md` §4(B2C 페르소나), §6 Phase 1
> 관련 SPEC / Dependencies: **`SPEC-ROUTE-001`**(`POST /api/routes/recommend`, 완료)과 **`SPEC-LOCALE-001`**(`POST /api/routes/localize`, 완료)의 출력을 그대로 소비한다. 본 SPEC은 두 백엔드 SPEC의 계약을 변경하지 않으며, `apps/api` 코드는 수정하지 않는다.
> 선행 관계: 본 SPEC은 `apps/web` 최초 스캐폴딩(루트 레이아웃, React Query Provider, `next.config.ts` rewrites)을 생성하는 첫 프론트엔드 SPEC이다. `SPEC-WEB-002`는 본 SPEC이 만든 스캐폴딩을 재사용하므로, 구현 순서는 반드시 SPEC-WEB-001 → SPEC-WEB-002 순이어야 한다.

---

## 1. Environment (환경)

- 실행 위치: `apps/web`(신규 디렉토리, 현재 코드 없음) — Next.js(React) + TypeScript, App Router.
- 대상 화면: `(traveler)` 라우트 그룹, 단일 페이지(`app/(traveler)/page.tsx`).
- 소비 API: 기존 백엔드(`apps/api`) 그대로 사용. `POST /api/routes/recommend` → `POST /api/routes/localize` 순차 체이닝(`structure.md` §6 데이터 흐름 1~2단계).
- 로컬 개발 전용 범위: 인증/로그인 없음(단일 사용자 데모), Vercel 배포는 범위 밖, `next dev`로 로컬에서 화면을 눈으로 확인하는 것이 목표.
- 기술 스택(`tech.md` §2.1에 이미 실시간 조회된 버전을 그대로 재사용, 재조회하지 않음):

| 패키지 | 버전 |
| --- | --- |
| next | 16.2.10 |
| react / react-dom | 19.2.7 |
| typescript | 6.0.3 |
| tailwindcss | 4.3.2 |
| shadcn (CLI) | 4.13.0 |
| @tanstack/react-query | 5.101.2 |
| vitest | 4.1.10 |
| @testing-library/react | 16.3.2 |

## 2. Assumptions (가정)

- `SPEC-ROUTE-001`/`SPEC-LOCALE-001` 백엔드는 이미 구현·커밋 완료 상태이며, 본 SPEC 구현 중 `apps/api` 코드 변경은 발생하지 않는다.
- 사용자는 단일 데모 사용자이며 로그인/세션 관리 없이 화면에 바로 접근한다.
- 관광 스팟 좌표(`spot_lat`/`spot_lon`) 등 입력 값은 폼 입력 또는 하드코딩된 샘플 데이터로 제공하며, 실제 Supabase 매장 DB와의 직접 연동은 프론트엔드 책임이 아니다(백엔드가 PostGIS 반경 검색으로 이미 처리).
- `eta_walk_min` 계산은 이미 백엔드에서 완료된 값이며, 프론트엔드는 Kakao Map/Mapbox API 키를 직접 다루지 않는다(`tech.md` §3, §8의 "서버사이드 전용" 제약 재확인, 프론트는 그 결과값만 표시).
- 로컬 개발 시 FastAPI 서버는 `http://localhost:8000`에서 `uvicorn main:app --reload`로 별도 실행 중이라고 가정한다.
- 브라우저→Next.js 개발 서버 요청은 `next.config.ts`의 `rewrites()`를 통해 FastAPI로 프록시되므로 CORS 설정(`CORSMiddleware`)은 필요하지 않다(승인된 기술 결정).

## 3. Requirements (EARS 형식 요구사항)

### R1 [Ubiquitous] — RouteCard 표시

시스템은 **항상** `RouteCard` 컴포넌트를 통해 추천된 각 매장의 `store_id`, `name`, `eta_walk_min`, `reason`, `theme_match`를 표시해야 한다.

### R2 [Event-Driven] — recommend → localize 순차 체이닝

WHEN 사용자가 관광 스팟 선택 폼(`tourist_spot`, `corridor_id`, `time_of_day`, `spot_lat`, `spot_lon`)을 제출하면,
THEN 시스템은 `POST /api/routes/recommend`를 호출하고, 그 응답의 `route`(`RouteDetail`)를 그대로 `POST /api/routes/localize`의 `route_json` 필드로 전달하여 즉시 후속 호출해야 한다.

### R3 [Event-Driven] — LanguageTabs 표시

WHEN `POST /api/routes/localize` 응답이 도착하면,
THEN 시스템은 `LanguageTabs` 컴포넌트를 통해 `results[]`의 각 언어(ko/en/ja)별 `summary`와 `sns_caption`을 탭 전환으로 표시해야 한다.

### R4 [Unwanted] — 할루시네이션 방지 (프론트엔드 표시 계층)

시스템은 API 응답(`RouteRecommendationResponse`, `LocalizeResponse`)에 포함되지 않은 매장 정보(영업시간, 메뉴 등)를 화면에 임의로 생성하여 표시**하지 않아야 한다**. 화면은 오직 API 응답 필드만 렌더링한다.

### R5 [State-Driven] — 로딩 상태 및 중복 제출 방지

WHILE `recommend` 또는 `localize` API 호출이 진행 중이면,
THEN 시스템은 로딩 상태를 표시하고 제출 버튼을 비활성화하여 중복 제출을 차단해야 한다.

## 4. Specifications (세부 스펙)

### 4.1 화면/라우트

- `app/(traveler)/page.tsx` — 스팟 선택 폼 + RouteCard 목록 + LanguageTabs를 단일 페이지에서 구성.
- `app/page.tsx` — 최소 랜딩(여행객 화면/소상공인 화면으로 이동하는 링크 2개, `SPEC-WEB-002`와 공유).
- `app/layout.tsx` — 루트 레이아웃(Tailwind 전역 스타일, React Query Provider). `SPEC-WEB-002`가 그대로 재사용.

### 4.2 컴포넌트

- `components/RouteCard.tsx` — R1 담당.
- `components/LanguageTabs.tsx` — R3 담당.

### 4.3 API 체이닝 흐름 (요약, 상세는 plan.md §1.4)

```
사용자 폼 제출
  → POST /api/routes/recommend (RouteRecommendationRequest)
  → 응답.route (RouteDetail)를 그대로
  → POST /api/routes/localize의 route_json에 대입
  → 응답.results[] (ko/en/ja)를 LanguageTabs에 렌더링
```

### 4.4 Traceability (추적성 태그)

- `@SPEC:WEB-001-R1` ~ `@SPEC:WEB-001-R5` — 구현 시 `apps/web/components/RouteCard.tsx`, `apps/web/components/LanguageTabs.tsx`, `apps/web/app/(traveler)/page.tsx`, `apps/web/lib/api-client.ts`에 태그 부여.

---

## HISTORY

- 2026-07-09: 최초 작성 (Phase 1B 후보 제안 승인 후 Phase 2 파일 생성, 분리안(SPEC-WEB-001/002) 및 Next.js rewrites 프록시 기술 결정 반영)
