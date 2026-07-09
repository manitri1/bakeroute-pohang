# BakeRoute Pohang 로컬 실행 가이드

이 문서는 `apps/api`(백엔드)와 `apps/web`(프론트엔드) 두 앱을 로컬에서 실행하고,
브라우저에서 여행객/소상공인 화면을 눈으로 확인하는 방법을 설명합니다.

## 0. 저장소

GitHub 저장소: [github.com/manitri1/bakeroute-pohang](https://github.com/manitri1/bakeroute-pohang) (private)

```bash
git clone https://github.com/manitri1/bakeroute-pohang.git
cd bakeroute-pohang
```

이 저장소를 처음 clone했다면, 아래 2~5번 섹션(사전 준비 → 백엔드/프론트엔드 실행) 순서대로
진행하세요.

> **현재 이 개발 환경(Windows, `E:\work\ClaudeCode\BakeRoute Pohang`)의 실행 상태**
> (직접 확인한 사실 기준, 매번 최신 상태와 다를 수 있으니 실제로는 아래 명령으로 재확인하세요):
>
> - 백엔드는 **Docker Compose로 이미 컨테이너(`bakeroute-api`)가 떠 있으며 `healthy`** 상태입니다
>   (`docker compose ps`로 확인). 즉 9번 섹션의 Docker 방식이 현재 이 머신에서 실제로 사용 중인
>   방식이며, 4번 섹션의 `uv run uvicorn` 네이티브 실행은 **현재는 사용하지 않고 있습니다**(둘을
>   동시에 띄우면 안 됨 — 9번 섹션 "주의 사항" 참고).
> - `apps/web`의 의존성(`node_modules`)은 pnpm으로 **이미 설치되어 있습니다.** `pnpm install`은
>   건너뛰고 바로 `pnpm dev`로 실행할 수 있습니다.
> - 호스트 포트 `8000`은 이 머신의 다른 프로젝트 컨테이너(`matchmicer-backend`)가 이미 점유하고
>   있어서, 이 저장소는 백엔드 호스트 포트로 `8000` 대신 **`8001`**을 씁니다(1번 섹션 참고 상자
>   참조). 포트 `3000`(프론트엔드)은 현재 비어 있습니다.
> - `apps/api/.env`는 이미 생성되어 `OPENAI_API_KEY`가 컨테이너에 주입된 상태입니다(`.gitignore`
>   대상이라 저장소에는 포함되지 않음 — 새로 clone한 환경에서는 3번/9-1번 섹션대로 직접 만들어야
>   합니다).

## 1. 개요

BakeRoute Pohang은 2개의 앱으로 구성됩니다.

- `apps/api` — FastAPI 백엔드. `main.py`가 진입점이며 포트 `8001`에서 실행됩니다.
- `apps/web` — Next.js 16 / React 19 / TypeScript 프론트엔드. 포트 `3000`(Next.js 기본 포트)에서 실행됩니다.

프론트엔드는 `apps/web/next.config.ts`의 `rewrites()` 설정을 통해 `/api/:path*` 요청을
`http://localhost:8001/api/:path*`로 그대로 프록시합니다. 즉, **백엔드는 반드시 8001번 포트에서
실행되어야** 프론트엔드가 정상 동작합니다. 이 프록시 덕분에 브라우저 입장에서는 모두 같은 origin(`localhost:3000`)
요청으로 보이므로 CORS 설정이 필요 없습니다(백엔드에 `CORSMiddleware`가 없는 이유이기도 합니다).

> 참고: FastAPI/uvicorn 기본 예제는 흔히 8000번 포트를 사용하지만, 이 프로젝트는 로컬 개발 환경에서
> 8000번이 다른 서비스와 충돌하는 경우가 많아 **8001번을 기본값으로 채택**했습니다. 만약 8001번마저
> 이미 사용 중이라면, `docker-compose.yml`의 `ports`(호스트 쪽 포트)와 `apps/web/next.config.ts`의
> `destination` URL, 그리고 4번 섹션의 `--port` 값 세 곳을 **모두 동일한 값으로** 함께 바꿔야 합니다.

두 화면은 랜딩 페이지(`/`)에서 링크로 연결됩니다.

- `/traveler` — 여행객 화면 (동선 추천, SPEC-WEB-001)
- `/merchant` — 소상공인 화면 (콘텐츠 승인 큐, SPEC-WEB-002)

## 2. 사전 준비

- Python 3.11 이상 (`apps/api/pyproject.toml`의 `requires-python = ">=3.11"` 기준. 참고로 리포지토리 설명상
  개발 환경은 Python 3.13을 사용합니다.)
- [uv](https://docs.astral.sh/uv/) — `apps/api`의 의존성 관리 도구 (`uv.lock` 파일 존재)
- Node.js LTS 버전 (Next.js 16 / React 19 기준 최신 LTS 권장)
- [pnpm](https://pnpm.io/) — `apps/web`의 의존성 관리 도구

> 주의: `apps/web`은 `pnpm-lock.yaml`과 `pnpm-workspace.yaml`로 관리되는 **pnpm 프로젝트**입니다.
> `npm install`이 아니라 `pnpm install`을 사용해야 합니다. (자세한 내용은 8번 트러블슈팅 참고)

pnpm이 설치되어 있지 않다면 아래 중 하나로 설치할 수 있습니다.

```bash
corepack enable
corepack prepare pnpm@latest --activate
```

또는

```bash
npm install -g pnpm
```

## 3. 환경 변수 설정

이 프로젝트는 `.env` 파일을 자동으로 읽어들이는 코드(dotenv 등)가 없습니다. 즉, 아래 환경 변수는
**셸(터미널) 세션 또는 OS 환경 변수로 직접 export**해야 백엔드 프로세스가 인식합니다.

- `OPENAI_API_KEY` — **필수**. `apps/api/services/llm_orchestration.py`에서 `AsyncOpenAI()`를
  인자 없이 생성하는데, 이는 OpenAI SDK 기본 동작에 따라 이 환경 변수를 자동으로 읽습니다.
  이 값이 없으면 LLM을 호출하는 엔드포인트(동선 다국어 생성 `/api/routes/localize`,
  소상공인 콘텐츠 생성 `/api/merchant/generate-content`)가 호출 시점에 실패합니다.
- `SUPABASE_DB_URL` — **선택사항**. 로컬 데모 실행에는 필요 없습니다. 현재 `routes.py`, `localize.py`,
  `merchant.py` 세 라우터는 모두 인메모리 구현체(`InMemoryStoreRepository`, `InMemoryRouteCopyCache`,
  `InMemoryMerchantContentStore`)를 기본값으로 사용하며, 이 구현체들은 데이터베이스 연결이 전혀 필요
  없습니다. `SUPABASE_DB_URL`은 PostGIS 기반 구현체(`PostGISStoreRepository` 등)에서만 사용되는데,
  이 구현체들은 현재 라우터에 기본 연결되어 있지 않습니다. 즉, 향후 운영 환경 전환을 위해 존재하는
  값이며 오늘 로컬에서 앱을 띄우는 데는 설정하지 않아도 됩니다.

셸별 환경 변수 설정 예시:

Bash / Git Bash:

```bash
export OPENAI_API_KEY="sk-..."
```

PowerShell:

```powershell
$env:OPENAI_API_KEY = "sk-..."
```

## 4. 백엔드 실행 (`apps/api`)

`apps/api` 디렉터리로 이동한 뒤 진행합니다.

1) 의존성 설치 (기본 의존성만):

```bash
uv sync
```

개발용 의존성(pytest, ruff 등)까지 포함해서 설치하려면, `pyproject.toml`의
`[project.optional-dependencies]`에 정의된 `dev` 그룹을 `--extra` 플래그로 설치합니다.

```bash
uv sync --extra dev
```

2) 서버 실행 (반드시 8001번 포트):

```bash
uv run uvicorn main:app --reload --port 8001
```

3) Health check 확인:

```bash
curl http://localhost:8001/health
```

정상이라면 다음과 같은 응답을 받습니다.

```json
{"status":"ok"}
```

## 5. 프론트엔드 실행 (`apps/web`)

`apps/web` 디렉터리로 이동한 뒤 진행합니다. (2번에서 언급했듯 `npm`이 아니라 `pnpm`을 사용합니다.)

1) 의존성 설치:

```bash
pnpm install
```

2) 개발 서버 실행:

```bash
pnpm dev
```

기본적으로 `http://localhost:3000`에서 서비스됩니다.

프론트엔드 자체는 로컬 개발을 위해 별도로 설정해야 하는 환경 변수가 없습니다(`apps/web`에는
`.env` 사용 코드가 없습니다).

## 6. 브라우저 확인 절차 (수동 테스트 시나리오)

백엔드(8001번 포트)와 프론트엔드(3000번 포트)를 모두 띄운 상태에서 진행합니다. 두 플로우 모두
백엔드 프로세스에 `OPENAI_API_KEY`가 설정되어 있어야 정상 동작합니다(`/api/routes/localize`와
`/api/merchant/generate-content` 모두 LLM을 호출하기 때문입니다).

1. 브라우저에서 `http://localhost:3000` 접속 → "BakeRoute Pohang" 랜딩 페이지와 함께
   "여행객 화면", "소상공인 화면" 두 개의 링크가 보이는지 확인합니다.
2. "여행객 화면" 클릭 → `/traveler`로 이동 → 장소 선택(spot-selection) 폼을 채우고 제출 →
   RouteCard 결과와 언어 탭(LanguageTabs, ko/en/ja)이 표시되는지 확인합니다.
3. 랜딩 페이지로 돌아가 "소상공인 화면" 클릭 → `/merchant`로 이동 → 콘텐츠 생성 폼을 채우고
   제출 → ApprovalQueue 미리보기에 `approval_status` 배지가 표시되는지 확인합니다.
4. 승인(approve) 또는 거절(reject) 버튼을 클릭해 배지 상태가 갱신되는지 확인합니다.

## 7. 테스트 / 린트 / 타입체크 명령어 모음

### 백엔드 (`apps/api`)

```bash
# 테스트 실행 (pytest, coverage 설정은 pyproject.toml에 이미 포함)
uv run pytest

# 린트
uv run ruff check .
```

`SUPABASE_DB_URL`이 설정되어 있지 않으면 `@pytest.mark.supabase`로 표시된 테스트(라이브 Supabase
연결이 필요한 테스트)는 `tests/conftest.py`의 `pytest_collection_modifyitems`에 의해 자동으로
skip 처리되므로, 로컬에서는 별도 설정 없이 나머지 테스트만 실행됩니다.

### 프론트엔드 (`apps/web`)

```bash
# 테스트 (vitest, 1회 실행)
pnpm test

# 테스트 (watch 모드)
pnpm run test:watch

# 린트
pnpm run lint

# 타입 체크 (package.json에 별도 스크립트가 없으므로 tsc를 직접 실행)
pnpm exec tsc --noEmit
```

## 8. 트러블슈팅

### CORS 오류가 걱정된다면

`apps/web/next.config.ts`의 `rewrites()` 설정이 `/api/:path*` 요청을 서버 사이드에서
`http://localhost:8001/api/:path*`로 프록시하기 때문에, 브라우저 입장에서는 항상 같은 origin
요청입니다. 따라서 CORS 관련 설정을 백엔드에 추가할 필요가 없으며, CORS 오류가 발생한다면 다른
포트에서 백엔드를 실행하고 있지 않은지(8001번이 맞는지)부터 확인하세요.

### 포트 충돌

- 8001번 포트가 이미 사용 중이면 백엔드가 뜨지 않거나 다른 프로세스와 충돌합니다. 다른 프로세스를
  종료하거나, `--port` 옵션을 바꿀 경우 반드시 `apps/web/next.config.ts`의 프록시 대상 URL도 함께
  수정해야 합니다.
- 3000번 포트가 사용 중이면 Next.js가 자동으로 다음 사용 가능한 포트(3001 등)를 사용할 수 있습니다.
  이 경우 URL을 콘솔 출력에서 다시 확인하세요.

### `OPENAI_API_KEY`가 없을 때 증상

- 동선 다국어 생성(`/api/routes/localize`)이나 소상공인 콘텐츠 생성(`/api/merchant/generate-content`)
  호출 시 서버 쪽에서 OpenAI 인증 오류가 발생하며 요청이 실패합니다.
- 헬스체크(`/health`)나 인메모리 데이터 기반의 다른 엔드포인트는 이 값과 무관하게 정상 동작합니다.
- 해결: 백엔드를 실행하는 셸(터미널) 세션에 `OPENAI_API_KEY`를 export한 뒤 서버를 재시작하세요.

### `pnpm` 명령을 찾을 수 없을 때

`apps/web`은 pnpm 프로젝트이므로 pnpm이 설치되어 있어야 합니다. 2번 "사전 준비" 섹션의 설치 방법을
참고하세요.

### `SUPABASE_DB_URL`을 설정했는데도 동작이 바뀌지 않을 때

현재 세 라우터(`routes.py`, `localize.py`, `merchant.py`)는 모두 인메모리 구현체를 기본으로
사용하도록 코드에 고정되어 있으며, `SUPABASE_DB_URL`을 설정한다고 해서 자동으로 PostGIS 구현체로
전환되지 않습니다. 이는 향후 운영 전환을 위한 준비 단계이며, 현재 시점에는 정상적인 동작입니다.

## 9. Docker Compose로 백엔드 실행 (선택)

이 섹션은 4번 "백엔드 실행" 방법(`uv run uvicorn ...`)을 **대체하는 것이 아니라**, Docker가 설치된
환경에서 백엔드만 컨테이너로 띄워보고 싶을 때 사용할 수 있는 대안입니다. 프론트엔드(`apps/web`)는
이 섹션의 범위 밖이며, 여전히 5번 섹션대로 `pnpm`으로 네이티브 실행해야 합니다(Next.js 프록시가
바라보는 주소는 `http://localhost:8001`이므로, 백엔드를 컨테이너로 띄우든 `uv run uvicorn`으로
띄우든 8001번 포트만 맞으면 프론트엔드는 동일하게 동작합니다).

### 사전 준비

- Docker Desktop(Windows/macOS) 또는 Docker Engine + Compose v2(Linux)가 설치되어 있어야 합니다.
- `docker compose version` 명령으로 Compose v2가 인식되는지 확인하세요.

### 1) 환경 변수 파일 준비

`apps/api/.env.example`을 복사해 `apps/api/.env`를 만들고 필요한 값을 채웁니다.

```bash
cp apps/api/.env.example apps/api/.env
```

`apps/api/.env` 파일 안에서 `OPENAI_API_KEY`를 설정합니다(3번 섹션과 동일하게, LLM을 호출하는
`/api/routes/localize`, `/api/merchant/generate-content` 두 엔드포인트에서만 필요합니다).

```
OPENAI_API_KEY=sk-...
```

> 참고: `docker-compose.yml`은 `apps/api/.env`를 `env_file`로 읽어들이며, 이 파일이 없어도
> `docker compose up` 자체는 정상적으로 시작됩니다(`/health`는 `OPENAI_API_KEY` 없이도 동작합니다).
> 단, 이 방식은 3번 섹션에서 설명한 셸의 `export OPENAI_API_KEY=...` 값을 **자동으로 읽어오지
> 않습니다** — 컨테이너에 값을 전달하려면 반드시 `apps/api/.env` 파일에 직접 적어야 합니다.
>
> `SUPABASE_DB_URL`은 3번 섹션과 마찬가지로 선택 사항이며, 비워 두어도 무방합니다(현재 모든
> 라우터가 인메모리 구현체를 기본으로 사용하기 때문입니다).

### 2) 빌드 및 실행

리포지토리 루트(`docker-compose.yml`이 있는 위치)에서 실행합니다.

```bash
docker compose up --build
```

`apps/api/Dockerfile`은 `uv`를 사용한 멀티스테이지 빌드로 의존성을 설치하며, 컨테이너는
`uvicorn main:app --host 0.0.0.0 --port 8001`으로 실행됩니다(`--reload` 없이, 프로덕션과
동일한 방식). 포트는 호스트의 8001번으로 매핑되므로, 4번 섹션의 네이티브 실행과 동일한 주소로
접근할 수 있습니다.

백그라운드로 띄우려면 `-d` 옵션을 추가합니다.

```bash
docker compose up --build -d
```

### 3) Health check 확인

```bash
curl http://localhost:8001/health
```

정상이라면 다음과 같은 응답을 받습니다.

```json
{"status":"ok"}
```

컨테이너 자체에도 `HEALTHCHECK`가 설정되어 있어, `docker compose ps`로 `healthy` 상태를 확인할
수도 있습니다.

### 4) 종료

```bash
docker compose down
```

### 주의 사항

- 4번 섹션의 네이티브 실행(`uv run uvicorn`)과 이 섹션의 컨테이너 실행은 둘 다 8001번 포트를
  사용하므로 **동시에 띄우면 포트 충돌**이 발생합니다. 둘 중 하나만 실행하세요.
- 이미지에는 `OPENAI_API_KEY`나 다른 비밀 값이 빌드 타임에 포함되지 않습니다. 반드시
  `apps/api/.env` 파일(또는 배포 환경의 시크릿 관리 방식)을 통해 컨테이너 실행 시점에 주입해야
  합니다.
- 이 섹션은 `apps/api`(백엔드)에만 적용됩니다. `apps/web`은 여전히 5번 섹션대로 `pnpm dev`로
  네이티브 실행하세요 — 프론트엔드용 Docker 설정은 이 문서의 범위에 포함되어 있지 않습니다.
