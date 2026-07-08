# BakeRoute Pohang — Technology Stack (tech.md)

> 근거 문서: `refs/BakeRoute master-blueprint.md`, `refs/bakeroute_phase_01~03.md` 구현 노트
> 작성일: 2026-07-08 · 언어: 한국어(ko)
> 버전 조회 방법: npm registry / PyPI 실시간 조회 (2026-07-08 기준 최신 안정 버전, alpha/beta/rc 제외)

---

## 1. 기술 스택 요약

| 레이어 | 기술 | 비고 |
| --- | --- | --- |
| Frontend | Next.js(React) + TypeScript | SSR, SEO 친화적 랜딩, 여행 동선 뷰, merchant dashboard |
| UI | Tailwind CSS + shadcn/ui | 일관된 UI 구성 |
| 데이터 패칭 | React Query (TanStack Query) | 캐싱, 재조회 비용 절감 |
| 지도 렌더링 | react-kakao-maps-sdk 또는 Mapbox GL JS | 마커·동선 표시 |
| Frontend 배포 | **Vercel** | Edge Functions, 프리뷰 배포 |
| Backend | FastAPI(Python) | AI 워크플로우, 지리정보 로직, 외부 API 오케스트레이션 |
| Backend 배포 | **Railway** | 컨테이너 배포 |
| Database | **Supabase** (PostgreSQL + PostGIS) | 매장/위치 매칭, 경로 생성, 거리 기반 추천, Auth 포함 가능 |
| LLM Provider | **OpenAI API** | 동선 추천 사유, 다국어 카피, 소상공인 콘텐츠 생성 |
| 비동기 작업 | Celery 또는 Dramatiq + Redis | 콘텐츠 생성, 수요 예측 배치 (Phase 2 이후) |
| 백엔드 테스트 | pytest | 커버리지 목표 80%+ |
| 프론트엔드 테스트 | Vitest + React Testing Library | 커버리지 목표 80%+ |
| CI/CD | GitHub Actions | 빌드/테스트/배포 파이프라인 |
| 모니터링 | Sentry | 에러 추적, 향후 OpenTelemetry 고려 |
| 아키텍처 패턴 | 모듈형 모놀리스 (Modular Monolith) | structure.md 참조 |

## 2. 라이브러리 버전 (실시간 조회 결과, 프로덕션 안정 버전만 채택)

### 2.1 Frontend (npm registry 조회 기준)

| 패키지 | 최신 안정 버전 | 용도 |
| --- | --- | --- |
| next | 16.2.10 | React 프레임워크, SSR/App Router |
| react | 19.2.7 | UI 라이브러리 |
| react-dom | 19.2.7 | React DOM 렌더러 |
| typescript | 6.0.3 | 정적 타입 검사 |
| tailwindcss | 4.3.2 | 유틸리티 CSS |
| shadcn (CLI) | 4.13.0 | shadcn/ui 컴포넌트 스캐폴딩 |
| @tanstack/react-query | 5.101.2 | 서버 상태 관리/캐싱 |
| react-kakao-maps-sdk | 1.2.1 | 카카오맵 렌더링 (국내 지도 옵션) |
| mapbox-gl | 3.25.0 | Mapbox GL JS (글로벌 지도 옵션) |
| vitest | 4.1.10 | 프론트엔드 단위/통합 테스트 |
| @testing-library/react | 16.3.2 | React 컴포넌트 테스트 |
| @sentry/nextjs | 10.64.0 | Next.js Sentry 통합 |

### 2.2 Backend (PyPI 조회 기준)

| 패키지 | 최신 안정 버전 | 용도 |
| --- | --- | --- |
| fastapi | 0.139.0 | 백엔드 API 프레임워크 |
| uvicorn | 0.50.2 | ASGI 서버 |
| pydantic | 2.13.4 | 데이터 검증/스키마 |
| sqlalchemy | 2.0.51 | ORM (Supabase Postgres 연동 보조) |
| supabase (python client) | 2.31.0 | Supabase 클라이언트 SDK |
| openai | 2.44.0 | OpenAI API 클라이언트 |
| httpx | 0.28.1 | 비동기 HTTP 클라이언트 (외부 API 호출) |
| celery | 5.6.3 | 비동기 작업 큐 (옵션 A) |
| dramatiq | 2.2.0 | 비동기 작업 큐 (옵션 B, 더 가벼운 대안) |
| redis | 8.0.1 | Celery/Dramatiq 브로커, 카피 캐싱 |
| sentry-sdk | 2.64.0 | 백엔드 에러 추적 |
| pytest | 9.1.1 | 백엔드 테스트 프레임워크 |

**버전 관리 원칙**: 위 버전은 2026-07-08 기준 npm registry / PyPI에서 조회한 최신 안정(stable) 릴리스이며, alpha/beta/rc 태그가 붙은 버전은 제외했다. 실제 `package.json`/`pyproject.toml` 고정 시점에는 재조회하여 breaking change 여부를 확인할 것을 권장한다(특히 `next`, `tailwindcss`, `typescript`는 메이저 버전이 자주 올라가므로 마이그레이션 가이드 확인 필수).

## 3. 개발 환경 설정

- **패키지 매니저**: Frontend는 pnpm 또는 npm, Backend는 uv 또는 pip + `pyproject.toml`
- **로컬 실행**:
  - Frontend: `apps/web`에서 `next dev`
  - Backend: `apps/api`에서 `uvicorn main:app --reload`
  - DB: Supabase 로컬 개발 스택(Supabase CLI) 또는 클라우드 프로젝트 직접 연동
- **환경 변수**: `OPENAI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`(백엔드 전용), `SUPABASE_ANON_KEY`(프론트엔드), `KAKAO_MAP_API_KEY` 또는 `MAPBOX_ACCESS_TOKEN`(서버사이드 전용, 클라이언트 노출 금지), `SENTRY_DSN`, `REDIS_URL`
- **Kakao/Mapbox 키 노출 방지**: 이동시간(`eta_walk_min`) 계산은 반드시 FastAPI 서버사이드에서 호출 — 클라이언트 직접 호출 시 API 키 노출 위험 (bakeroute_phase_01.md 구현 노트 참조)

## 4. 테스트 전략

| 대상 | 프레임워크 | 커버리지 목표 |
| --- | --- | --- |
| Backend (FastAPI 라우터/서비스) | pytest | 80%+ |
| Frontend (React 컴포넌트) | Vitest + React Testing Library | 80%+ |
| 스코어링 로직(결정론적 함수) | pytest (단위 테스트 우선) | 90%+ 권장 — 재현성이 핵심 가치이므로 |
| approval_status 상태 머신 | pytest (통합 테스트) | 100% 분기 커버 권장 — human-in-the-loop 강제 로직이므로 |

## 5. CI/CD

- **GitHub Actions**: PR마다 lint → 타입체크 → pytest/vitest → (main 브랜치 머지 시) Vercel/Railway 배포 트리거
- **배포 대상**: Frontend → Vercel(프리뷰 배포 자동 생성), Backend → Railway, DB → Supabase(마이그레이션은 `supabase/migrations` 디렉토리로 버전 관리)

## 6. 성능 및 보안 요구사항

- **성능**: 동선 추천 API는 스코어링(결정론적 코드)과 LLM 호출(사유 생성)을 분리해 응답 지연을 최소화. 다국어 카피는 언어별 병렬 호출(`asyncio.gather`)로 지연 단축.
- **보안**: `approval_status` 게이트는 백엔드 서비스 레이어에서 강제(structure.md 4.2 참조), Supabase Row Level Security(RLS)로 매장 사장님이 자신의 매장 데이터만 접근 가능하도록 제한, API 키(OpenAI/Kakao/Mapbox)는 전부 서버사이드 환경 변수로만 관리
- **모니터링**: Sentry로 프론트/백엔드 에러 추적, 향후 OpenTelemetry + Grafana/클라우드 로깅 확장 검토

## 7. TRUST 5 원칙 적용 현황 (신규 프로젝트 — 목표치)

| 원칙 | 목표 상태 | 적용 방식 |
| --- | --- | --- |
| Test-First (DDD) | 목표: 도입 | 스코어링 로직·approval_status 상태 머신은 SPEC 작성 후 테스트 우선 구현 |
| Readable | 목표: 준수 | ESLint/Prettier(프론트), ruff/black(백엔드) 적용 예정 |
| Unified | 목표: 준수 | 모듈형 모놀리스 라우터 구조 통일, 공통 Pydantic 스키마로 API 계약 일관성 확보 |
| Secured | 목표: 준수 | RLS, 서버사이드 API 키 관리, approval_status 백엔드 강제 |
| Trackable | 목표: 도입 | SPEC-TAG 기반 코드-문서 추적성 확보 (`/moai plan` 이후 SPEC 문서와 연동) |

## 8. 기술적 제약사항

- **랭킹 로직 LLM 미위임**: 재현성·응답속도·비용 예측을 위해 5요소 가중합 스코어링은 반드시 결정론적 코드(Python)로 수행하며 LLM에는 사유 생성만 위임 (structure.md 3.1 참조)
- **할루시네이션 방지**: 3개 에이전트(동선 추천/다국어 카피/소상공인 AX) 시스템 프롬프트 전체에 "제공된 데이터 외 사실 언급 금지" 제약 하드코딩 필수
- **API 키 노출 금지**: Kakao Map/Mapbox Directions API는 클라이언트에서 직접 호출 금지, 반드시 FastAPI 서버사이드 프록시 경유
- **Temperature 파라미터 단계별 분리**: 동선 추천 사유 생성 0.2~0.3, 다국어 카피 0.5~0.6, 메뉴 번역 0.3, SNS 초안 0.6~0.7, 리뷰 응대 0.3~0.4 (bakeroute_phase_01~03.md 구현 노트 기준)

---

## HISTORY

- 2026-07-08: 최초 작성 (fresh_install, refs/ 5개 문서 + npm registry/PyPI 실시간 버전 조회 기반)
