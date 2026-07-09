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

# SPEC-WEB-001: 구현 계획 (plan.md)

> 본 SPEC은 `apps/web`이 처음 생성되는 시점이므로, 화면 로직(§1.2 이후)뿐 아니라 프로젝트 전역 스캐폴딩(§1.1)까지 함께 정의한다. `SPEC-WEB-002`는 이 스캐폴딩을 재사용하며 중복 생성하지 않는다.

## 1. 기술 접근 방식

### 1.1 apps/web 스캐폴딩 (SPEC-WEB-002가 재사용할 공통 자산)

| 파일 | 역할 |
| --- | --- |
| `apps/web/package.json` | `next`, `react`, `react-dom`, `typescript`, `tailwindcss`, `@tanstack/react-query`, `vitest`, `@testing-library/react` 의존성 고정 (버전은 spec.md §1 표, tech.md §2.1 그대로) |
| `apps/web/next.config.ts` | `rewrites()`로 `/api/:path*` → `http://localhost:8000/api/:path*` 프록시 설정 (§1.3 참조) |
| `apps/web/tsconfig.json`, `apps/web/tailwind.config.ts` | 표준 Next.js 16 + Tailwind 4 설정 |
| `apps/web/app/layout.tsx` | 루트 레이아웃 + `lib/providers.tsx`의 `QueryClientProvider` 마운트 |
| `apps/web/app/page.tsx` | 최소 랜딩 페이지: `(traveler)`/`(merchant)` 화면으로 이동하는 링크 2개 |
| `apps/web/lib/providers.tsx` | React Query `QueryClientProvider` 래퍼 (client component) |
| `apps/web/lib/api-client.ts` | 상대 경로 기반 공통 fetch 래퍼(§1.5 참조) — `SPEC-WEB-002`가 이 파일에 함수를 추가하는 방식으로 재사용 |

### 1.2 SPEC-WEB-001 전용 신규 컴포넌트/파일

| 파일 | 역할 |
| --- | --- |
| `apps/web/app/(traveler)/page.tsx` | 스팟 선택 폼(`tourist_spot`, `corridor_id`, `time_of_day`, `spot_lat`, `spot_lon`) + RouteCard 목록 + LanguageTabs 조립. React Query `useMutation` 2개(recommend, localize)를 순차 체이닝(R2). |
| `apps/web/components/RouteCard.tsx` | `RecommendedStop`(store_id, name, eta_walk_min, reason, theme_match) 렌더링 (R1). shadcn/ui `Card` 컴포넌트 기반. |
| `apps/web/components/LanguageTabs.tsx` | `LocalizedRouteCopy[]`(ko/en/ja)를 shadcn/ui `Tabs` 컴포넌트로 전환 표시 (R3). |
| `apps/web/lib/types.ts` | 백엔드 Pydantic 모델과 1:1 대응하는 TypeScript 타입(`RouteRecommendationRequest/Response`, `LocalizeRequest/Response` 등) — `apps/api/models/route.py`, `models/localize.py` 필드명을 그대로 미러링해 계약 불일치를 방지. |

### 1.3 API 프록시 설정 (CORS 불필요)

`apps/web/next.config.ts`:

```ts
const nextConfig = {
  async rewrites() {
    return [
      { source: "/api/:path*", destination: "http://localhost:8000/api/:path*" },
    ];
  },
};
export default nextConfig;
```

브라우저는 항상 `http://localhost:3000/api/...`(same-origin)로 요청하고, Next.js dev 서버가 서버-서버로 FastAPI에 프록시하므로 `apps/api/main.py`에 `CORSMiddleware`를 추가할 필요가 없다(승인된 기술 결정, 백엔드 코드 무변경 유지 — DDD PRESERVE 원칙과도 부합).

### 1.4 recommend → localize 순차 체이닝 로직 (R2)

```ts
// app/(traveler)/page.tsx (개요)
const recommendMutation = useMutation({
  mutationFn: (req: RouteRecommendationRequest) =>
    apiClient.post<RouteRecommendationResponse>("/api/routes/recommend", req),
});

const localizeMutation = useMutation({
  mutationFn: (routeJson: RouteDetail) =>
    apiClient.post<LocalizeResponse>("/api/routes/localize", {
      route_json: routeJson,
      target_languages: ["ko", "en", "ja"],
    }),
});

async function handleSubmit(formValues: RouteRecommendationRequest) {
  const recommendRes = await recommendMutation.mutateAsync(formValues);
  await localizeMutation.mutateAsync(recommendRes.route); // route 필드를 그대로 상속
}
```

- `recommendMutation`과 `localizeMutation` 모두 `isPending` 상태를 OR 조건으로 묶어 R5(로딩/중복 제출 방지)의 단일 로딩 플래그로 사용한다.
- 두 호출 중 하나라도 실패하면 에러 상태를 표시하고 이후 단계를 진행하지 않는다(예: recommend 실패 시 localize를 호출하지 않음).

### 1.5 Milestone (우선순위 기준, 시간 예측 없음)

- **주요 목표(Primary Goal)**: `apps/web` 스캐폴딩(§1.1) 생성 + R2(recommend→localize 체이닝) 핵심 흐름 동작.
- **차순위 목표(Secondary Goal)**: R1(RouteCard)·R3(LanguageTabs) 컴포넌트 완성 및 스타일링(shadcn/ui 기본 컴포넌트).
- **최종 목표(Final Goal)**: R4(화면 표시 계층 할루시네이션 방지 — API 미포함 필드 임의 렌더링 금지 검증)·R5(로딩/중복 제출 방지) 구현 및 Vitest+RTL 커버리지 80%+ 달성.
- **선택 목표(Optional Goal)**: 지도 렌더링(`react-kakao-maps-sdk`/`mapbox-gl`) 연동 — 이번 SPEC 범위에서는 텍스트/카드 기반 표시로 충분하므로 선택 사항으로 유보.

## 2. 아키텍처 설계 방향

- `structure.md` §2 제안 디렉토리 구조를 그대로 따른다: `apps/web/app/(traveler)/`, `apps/web/components/`, `apps/web/lib/`.
- 백엔드(`apps/api`)는 무변경(DDD PRESERVE) — 프론트엔드는 순수 소비자(consumer) 역할만 수행한다.
- 인증 미들웨어, 세션 관리, Supabase Auth 연동은 이번 SPEC에서 다루지 않는다(승인된 범위 제외 사항).
- 지도(Kakao/Mapbox) 렌더링은 선택 목표로 유보하고, MVP 확인 목적상 카드 리스트 형태로 충분하다고 판단(structure.md 제안 스택 중 지도 부분만 스코프 축소).

## 3. 리스크 및 대응

| 리스크 | 설명 | 대응 |
| --- | --- | --- |
| API 계약 불일치 | `apps/web/lib/types.ts`의 TS 타입이 `apps/api/models/*.py`와 어긋나면 런타임 파싱 오류 발생 | `models/route.py`/`models/localize.py` 필드명을 그대로 미러링, 계약 테스트(선택)로 필드명 일치 확인 |
| recommend 실패 시 localize 호출 | recommend가 실패했는데 localize를 호출하면 undefined 참조 오류 발생 가능 | `mutateAsync`의 예외를 `try/catch`로 감싸고, recommend 실패 시 즉시 종료(§1.4) |
| 프록시 미설정 시 CORS 오류 | `next.config.ts` rewrites 누락 시 브라우저가 `localhost:8000`을 직접 호출해 CORS 에러 발생 | §1.3 rewrites 설정을 스캐폴딩 최우선 작업으로 배치, 로컬 실행 체크리스트에 포함 |
| 중복 제출 | 사용자가 로딩 중 버튼을 여러 번 클릭해 recommend가 중복 호출됨 | R5: `isPending` 상태로 버튼 `disabled` 처리 |

## 4. 품질 게이트

- Vitest + React Testing Library 커버리지 80%+ (`tech.md` §4 Frontend 목표).
- ESLint/Prettier 0건 (신규 프로젝트이므로 베이스라인은 0 — `lsp-baseline.json` 참조).
- 타입체크(`tsc --noEmit`) 0 에러.
- 로컬 실행 체크: `apps/api`(`uvicorn main:app --reload`)와 `apps/web`(`next dev`)을 동시 실행한 상태에서 브라우저로 전체 흐름이 동작해야 함(acceptance.md Definition of Done).

---

## HISTORY

- 2026-07-09: 최초 작성
