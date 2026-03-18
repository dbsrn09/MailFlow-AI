# Universal Email Action Platform (Mailflow AI)

비정형 이메일 데이터를 **정형화된 비즈니스 액션**으로 변환하는 엔터프라이즈급 미들웨어이다.  
단순 분류기를 넘어, 어떤 도메인이 들어와도 본문 맥락을 스스로 파악해 데이터를 추출하는 **구조적 범용성**을 지향한다.

## 문제 정의

이메일은 업무의 “사실상 표준 인터페이스”이지만 데이터는 비정형이다. 조직은 다음을 반복한다.

- **분류**: 어떤 산업/업무 유형인가를 사람 눈으로 확인한다.
- **추출**: 핵심 필드를 복사해 시스템(ERP/CMMS/CRM/스프레드시트)에 입력한다.
- **맥락 유지**: “지난번과 같이”, “이전 상태 기준으로” 같은 지시를 기억하고 반영한다.
- **액션 실행**: 티켓 생성, 승인 요청, 일정 등록, 발주/출고, 설비 점검 요청 등을 실행한다.

Mailflow AI는 이메일을 **(1) 산업군/의도 판단 → (2) 스키마리스 추출(JSONB) → (3) 장기 메모리 결합 → (4) 액션 라우팅**으로 변환한다.

## 핵심 아키텍처

### 1) Ingestion (Gmail 실시간 수집)

- **Gmail API + OAuth 2.0** 기반으로 실시간(또는 폴링) 메일 수집을 수행한다.
- 메일 원문을 표준 형태로 정규화해 `EmailMessage`로 저장한다.
- 첨부파일/스레드/라벨/헤더(From/To/Date/Message-Id/In-Reply-To)를 보존한다.

### 2) Universal Router (도메인 고정 없는 판단)

- 프롬프트에서 업종을 고정하지 않고, LLM이 본문의 전문 용어/맥락을 분석해 다음을 산출한다.
  - **Industry**: 산업군(반도체/유지보수/쇼핑몰/개인사업자 등)
  - **Intent**: 의도(장애/요청/발주/반품/견적/정산/승인/정보성 등)
- 산출은 “라벨링”이 아니라 후속 추출/액션의 **라우팅 키**로 사용한다.

### 3) Schema-less Extraction (자율 추출, JSONB)

- 판단된 도메인(Industry)과 의도(Intent)에 맞춰 핵심 데이터 **5개 내외**를 자율 추출한다.
- 데이터는 `extracted_data`(JSONB)에 저장하여 도메인별 스키마 폭발을 피한다.
- 예시
  - 반도체 공장: `equipment_id`, `line`, `yield`, `lot_id`, `symptom`
  - 쇼핑몰: `order_id`, `sku`, `qty`, `address`, `issue_type`
  - 개인사업자: `invoice_no`, `amount`, `bank`, `due_date`, `counterparty`

### 4) Long-term Memory (Hybrid RAG)

단순 벡터 검색만으로는 “지난번과 똑같이”를 안정적으로 처리하기 어렵다.  
Mailflow AI는 **요약 테이블(정형) + 벡터 DB(pgvector)**를 결합한다.

- **User Final State Summary**: 사용자/업무 단위의 “최종 상태 요약”을 구조적으로 저장한다.
  - 예: “마지막으로 처리한 설비: E-102, 상태: 조치 완료, 다음 점검: 2026-04-01”
- **pgvector**: 이메일 본문/추출 결과/액션 로그를 임베딩해 유사 맥락을 탐색한다.
- 라우팅 시 두 기억원을 함께 조회해, 오래된 이메일(예: 100개 전)의 맥락까지 연결한다.

### 5) Action Orchestration (미들웨어)

추출 결과는 도메인별 커넥터(예: Jira/ServiceNow/Slack/ERP/구글 캘린더/사내 시스템 API)로 전달된다.

- **사내 유지보수**: 장애 접수 → 티켓 생성 → 담당자 할당 → SLA 트래킹
- **공장**: 설비 이상 → 설비/라인 컨텍스트 조회 → 점검 작업지시 생성
- **개인사업자**: 입금 확인 → 세금계산서/정산 → 후속 안내 메일/문자

## 기술 스택

- **Backend**
  - **FastAPI**: AI 추론, 파이프라인 오케스트레이션, 비동기 API
  - **Django**: 사용자 인증, 어드민, 핵심 데이터 모델/마이그레이션
- **Frontend**
  - **Next.js + Tailwind CSS**: 운영 대시보드
  - **Plotly**: 도메인별 동적 위젯(추출 필드 분포, 처리량, 실패율, SLA 등)
- **Database**
  - **PostgreSQL**
  - **JSONB**: `EmailAnalysis.extracted_data`로 범용 스키마
  - **pgvector**: 임베딩 저장/검색
- **Async Task**
  - **Celery + Redis**: 대량 메일 분석, 재시도, 백필/리프로세싱
- **Infrastructure (예정)**
  - **AWS**: EC2, RDS, Route 53, ACM(HTTPS), 배포 자동화

## 리포지토리 구조(로컬 개발 기준)

```
mailflow_ai/
  docker-compose.yml
  .env.example
  README.md
  backend/
    django_app/
      manage.py
      config/
      mailflow/
      requirements.txt
      Dockerfile
    fastapi_app/
      app/
      requirements.txt
      Dockerfile
    worker/
      requirements.txt
      Dockerfile
  frontend/
    package.json
    next.config.js
    Dockerfile
    tailwind.config.js
    postcss.config.js
    src/
```

## 로컬 실행(원커맨드)

### 사전 요구사항

- Docker Desktop
- `docker compose` 사용 가능 환경

### 1) 환경변수 준비

`.env.example`를 `.env`로 복사해 값만 채운다.

### 2) 부팅

```bash
docker compose up --build
```

### 3) 접속

- **Django**: `http://localhost:8000/` (관리자: `/admin/`)
- **FastAPI**: `http://localhost:8001/` (문서: `/docs`)
- **Frontend(Next.js)**: `http://localhost:3000/`

## 데이터 모델(핵심)

### EmailAnalysis (범용 추출 결과)

- `extracted_data`는 JSONB 컬럼이며, 도메인별 핵심 필드를 유연하게 담는다.
- `industry`, `intent`는 Universal Router의 결과를 저장한다.
- `confidence`는 추출/분류 신뢰도를 저장한다.

## 확장성(개인사업자 ~ 공장까지)

이 프로젝트는 “도메인별 고정 스키마/고정 파서”를 지양한다.

- **스키마리스(JSONB)**: 도메인이 늘어도 DB 마이그레이션이 폭발하지 않는다.
- **범용 라우팅**: Industry/Intent를 라우팅 키로 사용해 커넥터/워크플로를 확장한다.
- **하이브리드 메모리**: 벡터 기반 유사성 + 사용자 상태 요약으로 “반복 업무”에 강하다.
- **비동기 처리**: 대량 수집/분석에도 큐 기반으로 확장 가능하다.

## 품질/운영 원칙(프로덕션 지향)

- **Idempotency**: 동일 메일/스레드의 중복 처리 방지이다.
- **Auditability**: 입력(원문) → 추출 → 라우팅 → 액션 실행 로그의 추적 가능성 보장이다.
- **Retry/Backoff**: 외부 API/LLM 호출은 재시도 정책을 가진다.
- **PII/보안**: 최소권한 OAuth, 비밀정보는 환경변수/Secret Manager로 관리이다.
- **관측성**: 구조화 로그/메트릭/트레이싱을 전제로 한다.

## 데이터 무결성/비용/UX 약점과 방어(반영 설계)

### 1) 데이터 무결성(환각) 방어

- **검증(Validation) 레이어**: 추출 결과는 FastAPI에서 업종/인텐트별 타입/범위/코드리스트 규칙으로 검증한다.
- **근거 스팬(Evidence) 정책**: 필드 값은 원문에서의 근거(문구/범위)와 함께 생성되며, 서버가 “근거 내에 값이 존재하는지”를 1차 검증한다.
- **Confidence 게이트**: `confidence < 0.8` 또는 검증 실패 시, 액션 실행은 보류하고 `EmailAnalysis.status=PENDING_REVIEW`로 저장해 대시보드에 “확인 필요”로 노출한다.

### 2) 성능/비용 방어(실시간 병목)

- **모델 티어링(Model Tiering)**: 1차 가치판단/라우팅은 경량 모델(또는 규칙)로 수행하고, 고난도 케이스만 상위 모델 호출이다.
- **시멘틱/템플릿 캐싱**: 반복되는 시스템 메일은 캐시된 결과로 처리해 LLM 호출을 회피한다.
- **토큰 최적화**: HTML 제거 후 Clean Text만 LLM에 전달해 토큰 사용량을 절감한다.
- **우선순위 큐**: Celery에서 `urgent/default/bulk` 큐로 분리해 긴급 메일 지연을 방지한다.

### 3) UX(문맥 과부하, Lost-in-the-middle) 방어

- **상태 저장형 DB 우선**: RAG 전에 `FinalStateSummary` 같은 “최종 상태 요약”을 먼저 읽고, 필요한 경우에만 pgvector 검색이다.
- **컨텍스트 최소화**: 전체 스레드를 프롬프트에 넣지 않고, 요약/근거 스팬 중심으로 컨텍스트를 구성한다.

## 수익화(3단계) 및 비용 방어(수익률 설계)

### 1단계: Free Tier (개인/테스트)

- 월 **50통 무료**
- 기본 분류/요약(경량 모델 위주)
- 분석 결과는 `PENDING_REVIEW` 중심으로 노출해 오탐 비용을 제한한다.

### 2단계: Pro (개인사업자)

- 월 **$19 ~ $29**
- 전용 추출 위젯, 캘린더/슬랙 등 기본 커넥터
- 월 **1,000통** 수준의 메일 처리량과 확정(Confirm) 워크플로 제공이다.

### 3단계: Business (공장/기업)

- 월 **$99+ (협의)**
- 하이브리드 메모리(RAG+상태요약) 확대, 대시보드 커스텀, 보안망(예: Azure OpenAI) 옵션
- 우선순위 큐/정책 기반 라우팅/감사 로그 강화이다.

### 과금/제한을 위한 최소 테이블(MVP)

- `Subscription`: 사용자별 플랜 상태 저장이다.
- `ApiQuota`: 플랜별 월간 메일/토큰 한도 정의이다.
- `UsageLog`: LLM 토큰/비용 사용량 기록이다.
- `LLMCache`: 반복 메일 캐싱(비용 방어)이다.
- `FinalStateSummary`: “지난번처럼” 요청을 위한 최종 상태 요약 저장이다.

## 다음 단계(로드맵 초안)

- Gmail OAuth 2.0 수집 파이프라인(웹훅/폴링) 구현
- Universal Router + Extraction 프롬프트/스키마 계약(5개 키 규칙) 고도화
- Hybrid RAG: 요약 테이블 설계 및 pgvector 인덱싱/쿼리 구현
- 도메인 커넥터 1~2개(예: Jira/Slack) MVP
- 멀티테넌시(조직/사용자 격리) 및 권한 모델 강화

## Gmail Pub/Sub Webhook 설정 가이드(인제션 완성)

Gmail Pub/Sub은 “메일 도착 알림”을 Pub/Sub Topic으로 보내고, Subscription이 우리 FastAPI 웹훅으로 Push한다.

### 1) Google Cloud 준비

- **프로젝트 생성**: Google Cloud Console에서 프로젝트를 만든다.
- **API 활성화**: `Gmail API`, `Pub/Sub API`를 활성화한다.
- **OAuth 동의화면/클라이언트**: OAuth Client(웹)를 만들고 리다이렉트 URI에 `GOOGLE_OAUTH_REDIRECT_URI`를 등록한다.

### 2) Pub/Sub Topic/Subscription

- Topic을 생성한다(예: `gmail-push-topic`).
- Subscription을 생성하고 Push Endpoint를 FastAPI로 지정한다.
  - Push Endpoint: `http(s)://<your-domain>/webhooks/gmail/push`

#### 보안 옵션 A: Shared Secret(가장 단순)

- `.env`에 `PUBSUB_SHARED_SECRET`를 설정한다.
- Push 요청 헤더에 `X-Webhook-Token: <PUBSUB_SHARED_SECRET>`를 추가하도록(중계 레이어가 있다면) 구성한다.

#### 보안 옵션 B: OIDC JWT 검증(권장)

- Subscription Push 인증에 OIDC를 사용하고, 서비스 계정을 지정한다.
- `.env`에 `GOOGLE_PUBSUB_OIDC_AUDIENCE`를 Push Endpoint URL로 설정한다.
- FastAPI는 `Authorization: Bearer <JWT>`를 검증한다.

### 3) Gmail Watch 등록(개념)

Gmail Push payload는 기본적으로 `historyId`를 중심으로 전달되며, 실제 `messageId` 목록은 `users.history.list`로 복원하는 구조이다.

#### 정석 처리 흐름(historyId 기반)

- **웹훅 수신**: `emailAddress`, `historyId`를 수신한다.
- **동기화 지점 조회**: DB의 `GmailSyncState.last_history_id`를 읽는다.
- **history.list 호출**: `startHistoryId=last_history_id`로 `users.history.list`를 호출해 새로 추가된 messageId를 수집한다.
- **멱등성 처리**: Redis `SETNX+TTL`로 `email+messageId` 중복을 제거한다.
- **비동기 인제스트**: 각 messageId에 대해 워커 태스크 `mailflow.ingest_and_analyze_gmail`을 enqueue 한다.
  - 워커가 Gmail API로 본문을 fetch하고 DB에 저장한 후 분석까지 수행한다.
- **동기화 지점 커밋**: 처리 후 `GmailSyncState.last_history_id = max(historyId, response.historyId)`로 업데이트한다.

#### 누락 방지/에러 케이스

- `startHistoryId`가 너무 오래되어 Gmail이 히스토리를 만료한 경우(보통 `404`)가 발생할 수 있다. 이 경우 watch 재등록 및 초기 동기화(예: 최근 N개 메일 스캔)가 필요하다.

#### 호출 비용/쿼터 최적화

- **history.list는 1회 호출로 여러 messageId를 복원**하므로, “웹훅마다 message.get”을 직접 때리는 것보다 효율적이다.
- 웹훅은 빠르게 끝내고, 본문 fetch/분석은 워커로 넘겨서 API 서버의 지연과 스파이크 비용을 방지한다.
- 한 웹훅에서 messageId가 많으면 `bulk` 큐로 흘려 보내 처리량을 제어한다.

## 404 자동 복구 + Watch 갱신(수집 졸업)

### 1) 404(Expired history) 자동 복구

- 워커 태스크 `mailflow.sync_from_history`에서 `users.history.list`가 `404`이면 “history 만료”로 판단한다.
- 자동으로 다음을 수행한다.
  - `mailflow.ensure_gmail_watch`: watch 재등록/갱신이다.
  - `mailflow.full_sync_recent_days(days=7)`: 최근 7일치 메시지 ID를 스캔하고, 누락된 메일을 비동기로 인제스트+분석한다.
- 복구 후 `GmailSyncState.last_history_id`는 새로운 `historyId` 기준으로 재정렬된다.

### 2) Watch 7일 만료 대응(자동 갱신)

- 워커 태스크 `mailflow.ensure_gmail_watch`는 만료 임계점(기본 36시간 전)에 도달하면 자동으로 `users.watch`를 다시 호출한다.
- `docker compose` 구성에는 `beat` 서비스가 포함되며, 매일 1회 `mailflow.renew_all_watches`가 실행된다.

### 3) 최초 가입(초기 동기화)

- Django OAuth 콜백에서 `mailflow.init_gmail_account`를 enqueue 한다.
- 해당 태스크는 watch를 등록하고, 최근 7일치 메일을 Full Sync로 분석 큐에 넣는다.

## 스마트 필터(Smart Filter)로 비용 최적화

Full Sync는 “최근 7일”이라고 해도 헤비 유저에서 호출량/비용이 폭발할 수 있다. 수집 단계에서 먼저 범위를 줄이고, 수집 후에도 한 번 더 걸러내는 구조이다.

### 1) 스캔 범위 축소(Gmail Query/Label)

- 워커의 `mailflow.full_sync_recent_days`는 Gmail `messages.list`의 `q` 파라미터를 사용한다.
- 기본값은 다음과 같이 “Primary 중심, Promotions/Social 제외”이다.
  - `SMART_FILTER_DEFAULT_QUERY=category:primary -category:promotions -category:social`
- 특정 라벨만 대상으로 하고 싶다면 `SMART_FILTER_LABEL_IDS`에 라벨 ID를 지정한다(쉼표 구분)이다.

### 2) 분석 대상 필터링(화이트리스트/블랙리스트)

- 워커가 메일 본문을 가져온 뒤 다음을 적용한다.
  - **화이트리스트 도메인**: `SMART_FILTER_WHITELIST_DOMAINS` 또는 `UserProfile.whitelist_sender_domains`
  - **블랙리스트 키워드**: `SMART_FILTER_BLACKLIST_KEYWORDS` 또는 `UserProfile.blacklist_keywords`
- 필터에 걸린 메일은 분석하지 않고 `EmailAnalysis.status=IGNORED`로 기록한다. 이는 운영자가 “무시된 메일 목록”을 확인할 수 있게 하기 위함이다.

## Hybrid RAG(pgvector) + Action Executor(승인형 실행)

### 1) pgvector 기반 의미 검색

- 워커는 메일 본문을 Clean Text로 만들고 임베딩을 생성해 `mailflow_emailembedding`에 저장한다.
- 현재 메일 임베딩으로 코사인 유사도 TOP 3를 조회해 `ContextBuilder.vector_hits`로 제공한다.
- 인덱스는 `ivfflat (vector_cosine_ops)`로 구성되며, 데이터가 충분히 쌓이면 성능이 개선된다.

환경변수:
- `EMBEDDING_PROVIDER` = `mock|openai`
- `OPENAI_API_KEY`, `OPENAI_EMBEDDING_MODEL`, `EMBEDDING_DIM`

### 2) 액션 실행(반드시 사용자 승인 기반)

- 분석 결과의 `action_items`는 “추천”이며 자동 실행하지 않는다.
- 사용자가 대시보드에서 버튼을 눌렀을 때만 FastAPI가 실행 엔드포인트를 호출한다.

엔드포인트:
- `POST /v1/analyses/{analysis_id}/actions/execute` with `approve=true`

실행 결과는 `EmailAnalysis.action_results(JSONB)`에 누적 저장된다.

