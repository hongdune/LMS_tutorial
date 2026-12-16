# CLAUDE.md

이 문서는 이 저장소에서 작업하는 Claude Code(및 개발자)를 위한 프로젝트 가이드다.
**결정 대기** 표시가 붙은 항목은 확정 전까지 임의로 구현하지 않는다.

## 1. 이 저장소의 위치

딥러닝을 **직접 코드를 고치고 실행하며 체득하는** 인터랙티브 LMS는 저장소 두 개로 나뉜다. 각 저장소는 별도의 Claude Code 세션에서 작업한다.

| 저장소 | 담당 | 작업 호스트 |
|---|---|---|
| [hongdune/LMS](https://github.com/hongdune/LMS) | 중앙 서버(FastAPI), 프론트엔드(Next.js), 코스 콘텐츠. **제품 요구사항 전체(2장)는 그 저장소의 CLAUDE.md가 원본이다** | OCI 인스턴스 |
| **hongdune/LMS_tutorial** (이 저장소) | 학생 PC에 설치하는 런타임 패키지 `lms_kernel` | 학생 PC (현재는 로컬 WSL) |

이 저장소가 맡는 것:
- `lms-runtime`: LMS origin과 토큰으로 제한한 Jupyter Server 실행
- `lms-runtime --colab <session>`: Colab CLI로 할당받은 Colab 런타임을 중계하는 로컬 브리지 (3장)
- 커널 안 헬퍼: 변수 인스펙터(LMS 2.9), 환경 점검(2.10), 시각화 위젯 출력 `lms_viz`(2.11)

맡지 않는 것: 화면, 계정, 콘텐츠, 진도, 퀴즈 채점. 프론트·서버 쪽 변경이 필요하면 계약 문서에 반영한 뒤 LMS 세션에 작업을 넘긴다.

### 인터페이스 계약
- 두 저장소의 경계는 [docs/runtime-contract.md](docs/runtime-contract.md)에 정의한다. **원본은 LMS 저장소에 있고** 이 파일은 사본이다.
- 계약을 바꿔야 하면 버전을 올리고 두 저장소의 파일을 같은 내용으로 갱신한다. 한쪽만 바뀐 상태로 커밋하지 않는다.
- 핵심 규칙 요약 (상세는 계약 문서):
  - 표준 Jupyter Server REST(`/api/kernels`)와 WebSocket(`/api/kernels/{id}/channels`)만 노출한다. 커스텀 HTTP API를 추가하지 않는다.
  - `127.0.0.1`에만 바인딩하고, `--origin`으로 받은 LMS origin만 허용한다.
  - 토큰은 실행 시마다 새로 만든다. 터미널 출력 외에는 로그·파일에 남기지 않는다.
  - 커널에 남기는 이름은 모두 `_lms_` 접두사를 쓴다.

## 2. 구성 (1단계)

```
OCI 인스턴스 (LMS 저장소)                   학생 PC: Windows + WSL (이 저장소)
 ├─ frontend   Next.js   :3000              └─ lms-runtime  Jupyter Server 127.0.0.1:8888
 └─ server     FastAPI   :8000                   ← local 커널 또는 Colab CLI 브리지
        ▲                                               ▲
        │ HTTP(S)                                       │ HTTP/WS (코드 실행)
        └──────────────── Windows 브라우저 ──────────────┘
```

- Windows 브라우저가 OCI의 LMS 사이트를 열고, 코드 실행은 `http://localhost:8888`로 보낸다. WSL2의 localhost 포워딩으로 WSL 안의 `127.0.0.1:8888`에 도달해야 한다.
- 커널은 Jupyter 표준(`jupyter_server` + `ipykernel`)을 쓴다. `exec()`로 직접 구현하지 않는다(rich output, interrupt, 스트리밍을 그대로 얻기 위해).
- 학생 코드는 학생 본인의 런타임에서만 실행된다. 이 패키지는 학생 자신의 PC에서 학생 자신의 코드를 실행하는 것이 전제이며, 여러 사람이 한 런타임에 붙는 구성은 지원하지 않는다.

## 3. Colab 런타임 — Colab CLI 브리지 (확정)

조사 기준: 2026-11. 외부 앱용 공개 API는 없고, Google(`googlecolab` 조직)이 공식 클라이언트 두 가지를 공개했다: VS Code 확장(colab-vscode)과 **Colab CLI**([google-colab-cli](https://github.com/googlecolab/google-colab-cli), Apache-2.0). 이 프로젝트는 Colab CLI를 사용한다.

동작 흐름:
1. 학생이 런타임 호스트(자기 PC/WSL)에서 `colab new --gpu ...`로 Colab 런타임을 할당받는다. Google OAuth 로그인은 CLI가 직접 처리한다.
2. CLI는 할당 응답의 `runtimeProxyInfo { url, token, tokenExpiresInSeconds }`로 Colab 런타임의 Jupyter API에 접속한다. 세션 정보는 `~/.config/colab-cli/sessions.json`에 저장된다.
   - REST 인증: `X-Colab-Runtime-Proxy-Token` 헤더
   - WebSocket 인증: `colab-runtime-proxy-token` 쿼리 파라미터
   - 참고 소스: `src/colab_cli/client.py`, `runtime.py`, `state.py`
3. `lms-runtime --colab <session>`이 `127.0.0.1`에 로컬 브리지를 연다. 브리지는 LMS 토큰과 origin을 검사한 뒤 Jupyter REST/WS를 Colab 프록시 URL로 중계하면서 프록시 토큰을 붙인다.
4. 브라우저 입장에서는 `local` 런타임과 똑같이 "URL + 토큰"이다.

설계 근거:
- 브리지를 두는 이유: 브라우저는 Colab 프록시에 직접 붙을 수 없다. 2026-11-03에 실측했다. 프록시는 `ACAO: *`를 붙이지만 `Origin` 헤더가 있는 요청과 preflight를 404로 거부한다. 프록시 토큰을 브라우저에 노출하지 않고 LMS 토큰과 origin을 검사해야 하므로 브리지는 어차피 필요하다.
- 약관 측면: Colab VM 안에 터널을 띄우지 않으므로 Colab FAQ의 "connecting to remote proxies"(유료 포함 전 런타임 금지) 조항과 충돌하지 않는다. 접속도 Google 공식 클라이언트 경로를 따른다.

구현 규칙:
- 우리 앱이 자체 OAuth 클라이언트로 `/tun/m/*` API를 직접 호출하지 않는다.
- Colab CLI의 Python 내부 모듈은 공개 API가 아니다. CLI 명령 출력이나 `sessions.json`처럼 덜 깨지는 경계를 통해 사용하고, CLI 버전을 고정한 뒤 업그레이드할 때 검증한다.
- 프록시 토큰에는 만료 시간이 있으므로 브리지가 갱신을 처리해야 한다.
- Colab 전용 메시지(`colab_request`, 예: Drive 인증 요청)는 1단계에서 무시한다.
- README 기준으로 CLI는 Linux/macOS만 지원한다. Windows 학생은 WSL이 필요하다.
- 공식 클라이언트를 사칭하는 헤더(`X-Colab-Client-Agent: colab-cli` 등)를 보내지 않는다. 프록시는 이 헤더 없이도 REST·WS에 응답한다.

### Colab CLI 실측 (google-colab-cli **0.7.5**, 2026-11-03, T4)
- 설치: Python **3.12 이상**이 필요하다. 커널 환경과 섞지 않도록 별도 venv(`~/.colab-cli`)에 설치하고 `~/.local/bin/colab`으로 링크한다. Ubuntu 24.04 시스템 python3.12에는 `venv` 모듈이 없을 수 있다(`python3.12-venv`가 필요하며, 이 PC에서는 anaconda 3.13을 썼다).
- 로그인: 처음 `colab` 명령을 실행할 때 CLI에 내장된 Google 클라이언트로 복사-붙여넣기 OAuth를 진행한다. 결과는 `~/.config/colab-cli/token.json`에 저장된다. README에는 기본값이 `adc`라고 적혀 있지만 코드 기본값은 `oauth2`다.
- 세션 파일 `sessions.json`에는 이름마다 `url`(`https://8080-<endpoint>.<region>.prod.r.colab.dev`), `token`, `token_expires_at`, `accelerator`가 있다. **프록시 토큰 수명은 1시간**이다.
- 갱신: CLI는 백그라운드에서 토큰을 갱신하지 않는다. 명령을 실행할 때 만료가 5분 안으로 남았거나 `status`/`sessions` 명령이면 `/tun/m/assignments`로 갱신한다. 서버에서 사라진 세션은 그때 파일에서 지운다. `colab stop`은 파일에서 바로 지운다.
- 프록시는 **WebSocket ping에 응답하지 않는다.** ping을 켜면 약 25초 만에 끊기고, 끄면 70초 넘게 유지된다.
- `colab stop` 직후에도 프록시는 약 85초 동안 REST에 200으로 응답한다. WS는 약 100초 뒤 닫힌다.
- Colab 커널은 `colab_kernel_launcher`(jupyter-server 2.20)다. 커널 Python은 3.12(11-03)에서 3.13(11-05)으로 바뀌었다. torch는 2.11.0+cu130이다. Contents API 루트는 파일시스템 `/`이고, API로 만든 커널의 `sys.path` 앞쪽에 절대 경로 `/`가 있다
- **CLI가 비밀값을 로그에 남긴다**: 명령마다 `~/.config/colab-cli/colab.log`(권한 0644)에 DEBUG 로그를 쓴다. 이 로그에 프록시 토큰, OAuth access token, **refresh token**이 들어간다. 실측에서 refresh token 2회를 확인했다. 끄는 옵션은 없다. `sessions.json`과 `token.json`도 0644다. 브리지는 CLI 호출을 토큰 만료 직전(약 1시간에 1회)과 장애 확인 때로 제한한다. 업스트림 이슈 제보 대상이다.
- **WS 끊김 (드묾, 완화됨)**: 실행 도중 프록시가 WS를 끊는 현상이 있다. 2026-11-03 오전에는 `import torch` 실행 중에 자주 재현됐지만, 같은 날 오후에는 자연 끊김이 24회 중 0회였다. 11-03 스크립트는 남아 있지 않아서, 아래 두 측정 오류(session 불일치, 읽기 취소) 중 어느 것이 있었는지 알 수 없다. 식별 헤더는 흉내 내지 않는다.
  - **재측정 (2026-11-05, T4, `scripts/colab_longrun.py`)**: `header.session`과 `session_id`를 같게 하고, 읽기를 취소하지 않는 스크립트로 쟀다. 처음 만든 스크립트는 `asyncio.wait_for(ws.read_message(), 1)`가 시간 초과로 읽기를 취소할 때 도착 중이던 메시지를 버렸다. local 런타임 대조군에서도 줄이 사라져서 알아냈다(고친 뒤 540/540)
    - 자연 끊김: 180초 GPU 셀(1초마다 출력) 브리지 9회 + 직접 4회에서 끊김 0회, 누락 0. 앞선 회차(읽기 버그가 있었지만 끊김 자체는 보인다)까지 합치면 약 2시간 스트리밍에서 업스트림 자연 끊김 1회였다. 그때 브리지 재연결이 핸드셰이크 시간 초과로 16.5초 걸렸고 그 사이 약 20줄이 재전송되지 않았다
    - 강제 끊김(30초 셀, 10초에 끊음): 끊는 순간 1줄이 사라지는 일이 session을 맞춰도 거의 매번 생긴다. B 6/6, A 즉시 재연결 5/6, A 5초 뒤 4/4(1~2줄). `execute_reply`와 `idle`은 16회 모두 도착했다. 11-03의 "15회 중 6회"는 session 불일치 때문이 아니었다
    - **WS 핸드셰이크 시간 초과**: 새 연결의 일부(35회 중 약 6회)에서 프록시가 WS 핸드셰이크에 15초(`CONNECT_TIMEOUT`) 안에 답하지 않았다. 첫 연결도 재연결과 같은 간격으로 다시 시도한다(2026-11-07). 재연결 중에도 같은 원인으로 10~16초가 걸린 적이 있다
  - 복구: Colab의 jupyter-server는 같은 `session_id`로 다시 붙으면, 끊긴 동안 쌓인 메시지를 재전송한다(강제 끊김 실측: 0.3초 안에 재전송).
  - **한계**: 끊기는 순간 주변의 메시지 약 1개는 재전송되지 않고 사라진다(강제 끊김 15회 중 6회, 5초 뒤 재연결하면 3회 모두). 프록시 쪽 옛 연결로 이미 나간 메시지로 보인다. 사라진 것이 `execute_reply`나 마지막 `status: idle`이면 프론트는 실행이 끝나지 않은 것처럼 보인다.
  - 브리지 기본값은 B: 업스트림만 같은 `session_id`로 다시 연결한다(약 0.5초, 브라우저 WS 유지). 첫 연결과 재연결 모두 재시도 간격은 0, 1, 2, 4, 8초(최대 5회)이고, 매번 REST로 커널이 있는지 먼저 확인한다(아래 "컨테이너 재시작"). 모두 실패하거나 커널이 404면 브라우저 WS를 1011로 닫는다. 진단용 숨김 옵션은 `--no-upstream-reconnect`와 `--debug-drop-upstream-after <초>`다. `--debug-drop-reply-once`는 local 모드에서도 쓸 수 있고, 커널마다 첫 셀(silent가 아닌 첫 실행)의 `execute_reply`와 그 실행의 `status: idle`을 브라우저로 보내지 않는다(응답 누락 재현용). `info()` 같은 silent 헬퍼 호출은 세지 않는다.

### 런타임 컨테이너 재시작 (2026-11-07, T4, CLI 0.7.5)
LMS 세션이 보고한 "사용 중 커널이 사라진다"(GPT/BERT 코스, 브리지 0.6.0)를 이 PC의 세션 `lms`에서 조사했다.
- **원인: Colab 런타임 컨테이너가 재시작됐다.** VM 할당과 프록시 URL은 그대로인데 컨테이너(PID 1 `/sbin/docker-init -- /datalab/run.sh`)가 21:39~21:47(UTC)에 8번 다시 시작했다. 재시작하면 Jupyter Server가 새로 뜨므로 커널이 모두 사라지고(새로 만든 커널도 다음 재시작에 404), **파일시스템도 초기화된다**(내려받은 모델, 복사한 헬퍼가 없어짐). 재시작 중에는 REST가 수십 초 걸리거나 실패한다
- **방아쇠: 존재하지 않는 커널로 WS를 열면 컨테이너가 재시작된다.** 프록시는 그런 WS에도 핸드셰이크(101)를 해 준다. 그 뒤 20~80초 안에 컨테이너가 재시작됐다. 직접 연결 실험 3/3(30초 유지, 0.2초 뒤 닫기 모두). 대조군은 재시작하지 않았다: 있는 커널로 WS 열고 닫기, WS가 열린 커널 DELETE 후 닫기, 7분 GPT-2 실행. 사건 로그에도 재시작마다 그 전에 `404 GET /api/kernels/<id>/channels`가 있었다. 정확한 메커니즘은 모른다(컨테이너 안 node 프록시 `/datalab/web/app.js`가 죽는 것으로 추정). googlecolab 이슈 제보 대상이다
  - 악순환: 재시작 → 커널 사라짐 → 프론트·브리지가 옛 커널로 WS 재연결 → 다시 재시작. 처음 한 번은 프론트가 지운 커널(21:37:37 shutdown)로 3초 뒤 WS를 다시 연 것이었다
  - 대책(0.6.1): 브리지는 업스트림 WS를 열기 전에 항상 `GET /api/kernels/<id>`로 확인하고, 404면 WS를 열지 않고 브라우저 WS를 1011로 닫는다. 한 번 404였던 커널 id는 기억해서 Colab에 다시 묻지 않는다. 실측: 브리지 경유로 없는 커널에 WS 3회 → 각 0.16초에 1011, 이후 107초 동안 재시작 없음
- 아니었던 것
  - 토큰: CLI의 `/tun/m/assignments`(`status`·`sessions`)는 호출할 때마다 새 프록시 토큰을 주지만, 20번 바꾼 뒤에도 옛 토큰이 계속 200이었다. 사건 때 404는 모두 Jupyter의 `Kernel does not exist` JSON이었다
  - OOM: 커널 cgroup(`/var/colab/cgroup/jupyter-children`, VM 시작부터 유지)의 `memory.events`가 `oom_kill 0`, `memory.peak` 1.1GiB / `memory.max` 11.2GiB였다
- 프록시가 토큰을 거부하면 **404에 빈 본문**이다(401/403이 아님). Jupyter의 404는 REST면 JSON(`{"message": ...}`), WS 핸드셰이크면 HTML 오류 페이지다. 브리지는 이 차이로 토큰 문제와 커널 없음을 가른다
- VM 안에서 Contents API로 읽을 수 있는 진단 정보: `/proc/stat` btime + `/proc/1/stat` starttime = 컨테이너 시작 시각, 위 cgroup 파일, `/proc/meminfo`. `/var/colab/app.log`는 Jupyter Server 로그(JSON 줄)인데 **WS 쿼리의 프록시 토큰이 그대로 남아 있으므로** 브리지는 읽지 않는다. `/var/colab/next-container-tag`가 `default-container-tag`와 다를 수 있다(이미지 교체 예정 표시로 보이며, 재시작과의 관계는 모른다)
- 같은 실험 중 Colab 커널에서 `huggingface_hub`가 `HF_TOKEN` 시크릿을 Colab UI에서만 읽을 수 있다는 경고를 낸다(학생 코드는 계속 실행된다)

### 유휴 종료와 컴퓨트 유닛 실측 (2026-11-05, T4, CLI 0.7.5)
- `colab usage`로 잔액·사용률·할당 수를 볼 수 있다. T4 할당 직후 사용률은 1.15/hr이었다
- Colab VM 안 jupyter-server의 `cull_idle_timeout`은 0(기본값)이다. `/root/.jupyter/jupyter_server_config.py`가 모두 주석이다. Colab 쪽 Jupyter는 유휴 커널을 종료하지 않는다
- **커널을 모두 지워도 과금은 계속된다**: 브리지로 커널을 `DELETE`(204)해 0개로 만든 뒤 6분 동안 사용률 1.15/hr, 할당 1개가 그대로였다. 그동안 잔액이 0.10 줄었다. 과금 단위는 커널이 아니라 VM 할당이다
- `colab stop` 직후 사용률 0.00/hr, 할당 0개가 됐다. 크레딧을 멈추는 방법은 VM 반납(`colab stop`)뿐이다
- 확인하지 못한 것: Colab이 오래 방치된 할당을 스스로 회수하는지(수 시간 관찰이 필요하다)
- 자동 반납 실측(브리지 `--idle-timeout 2`, T4 2회): 쉬기 시작한 지 약 3분 뒤(2분 + 60초 조회 간격) `colab stop`이 실행됐다. 이후 REST는 503을 돌려줬고 `colab usage`는 0.00/hr, 서버 쪽 세션은 0개였다
- **Colab 프록시는 `header.session`이 WS URL의 `session_id`와 다른 `execute_request`를 받으면 연결을 끊는다 (2026-11-05 확인)**
  - 증상: 실행 결과는 오지만 0.2초 뒤 close 프레임 없이 TCP가 닫힌다. `kernel_info_request`로는 끊기지 않는다. 클라이언트 라이브러리(tornado, websocket-client)와 핸드셰이크 헤더(Origin, User-Agent, Accept-Encoding)는 관계없다
  - 재현: 같은 세션에서 값이 같으면 2회 연속 실행이 5/5 유지됐고, 다르면 2/2 끊겼다
  - LMS 프론트는 `@jupyterlab/services` 7.6.5의 `requestExecute`만 쓴다. 이 라이브러리는 URL `session_id`와 모든 메시지 `session`에 같은 `_clientId`를 쓰므로 해당하지 않는다
  - 같은 날 "첫 실행 직후 커널이 사라진다"고 본 현상은 테스트 스크립트가 두 값을 따로 만들어서 생겼다. 브리지와 Colab의 문제가 아니었다. 모니터(새 세션 5회 × 우리 방식·CLI 라이브러리·`colab exec`)에서는 모두 유지됐다
  - 11-03의 간헐적 "WS 끊김"과 관계있는지는 모른다(그때 스크립트가 남아 있지 않다). 재측정 결과는 위 "WS 끊김"
  - 프록시가 가끔 `POST /api/kernels`에 500이나 JSON이 아닌 응답을 준다(커널을 많이 만들고 지운 세션에서 자주 나왔다). 다시 시도하면 201이었다
  - 90분 모니터(01:49~03:19, 새 T4 세션 33회, 리전 usw/use/ass/euw 등): 같은 session 값을 쓰는 우리 방식은 66회 중 64회 커널이 유지됐다. 나머지 2회는 REST 타임아웃 1회와 목록 조회 503 1회였고, 커널은 살아 있었다. CLI 라이브러리(식별 헤더 없음)는 32/32, `colab exec`는 32/33이었다. 실제 커널 유실은 없었고 일시적인 프록시 오류만 있었다
- `colab usage`·`colab sessions` 출력 (CLI 0.7.5, 2026-11-06 T4, 소스 `consumption.py`·`commands/session.py`): `usage`는 `Current balance: 576.13 compute units` / `Usage rate: 1.15/hr` / `Active assignments: 1` 세 줄이다(소수 둘째 자리, 원천은 `/tun/m/ccu-info`의 `consumptionRateHourly`). `sessions`는 할당마다 `[이름] <endpoint> | Hardware: T4 | Shape: Standard | Variant: GPU`이고, 없으면 `[colab] No active sessions found on server.`다. 이 PC가 모르는 할당은 `[?]`, Hardware는 `NONE`을 `CPU`로 보여 준다. `sessions`는 서버와 동기화하면서 토큰 갱신과 사라진 세션 정리를 같이 한다. 실행 시간은 두 명령 합쳐 약 2~3초다
- Colab VM의 `/`, `/content`, `/tmp`, `/root`는 같은 overlay 파일시스템이다. `shutil.disk_usage`의 total(약 253GB)·free는 VM 디스크 기준이고, used는 VM 시작 뒤 쓴 양(upper layer, 시작 직후 약 86MB)만 센다. API로 만든 커널의 작업 디렉터리는 `/`다
- 쉬는 커널의 `last_activity` (브리지 경유, T4, WS 연결 유지, 연결 수 1): 4분 동안 같은 값이었다. `--idle-timeout 3`에서 마지막 활동 4분 뒤 반납됐다. 자동 반납은 실제 Colab 조건에서도 동작한다

위험:
- "notebook UI 우회"·"원격 제어" 제한은 **컴퓨트 유닛 잔액이 0보다 클 때만** 풀린다. Pro+라도 월 할당량을 다 쓰면 제한 대상이 되고, 런타임이 예고 없이 종료될 수 있다.
- 세션 수명은 학생의 컴퓨트 유닛에 달려 있다.
- 비권장 대안: Colab 노트북 안에서 Jupyter Server와 터널(cloudflared 등)을 띄우는 방식. 위 프록시 금지 조항에 해당할 소지가 있어 쓰지 않는다.


## 4. 개발 규칙

- 언어: 학생에게 보이는 출력(터미널 안내 문구 등)은 한국어, 코드·식별자·커밋 메시지는 영어.
- 커널 연동은 실제 ipykernel을 띄우는 통합 테스트로 검증한다. 브리지는 가짜 업스트림(로컬 Jupyter Server)을 두고 REST/WS 중계를 테스트한다.
- 비밀값(LMS 토큰, Colab 프록시 토큰)은 로그에 남기지 않는다. 테스트 출력에도 찍지 않는다.
- `lms_kernel`은 학생 커널 환경에 설치되므로 의존성을 최소로 둔다. torch 같은 무거운 패키지는 필수 의존성에 넣지 않고, 있으면 쓰는 방식으로 다룬다.

### 명령어
주 개발 환경은 **WSL(Ubuntu)** 이다. 명령은 저장소 루트 기준이다.

```bash
# Python 환경 (최초 1회, Python 3.10 이상)
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
# 선택: torch·numpy가 있어야 하는 tests/test_frontend.py 테스트 9개는 없으면 건너뛴다([dev]에 없다)
.venv/bin/pip install numpy torch --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple

# 테스트 (현재 119개)
.venv/bin/pytest

# 런타임 실행 (출력되는 URL/Token을 LMS에 등록)
.venv/bin/lms-runtime --origin http://<OCI 주소>:3000 --port 8888
```

- root로 실행하면 `build_command`가 `--ServerApp.allow_root=True`를 붙인다(로컬 런타임과 테스트 모두 그대로 동작한다)

- 저장소는 WSL 파일시스템(예: `~/LMS_tutorial`)에 둔다. `/mnt/c/...`에서 작업하지 않는다.
- `.venv`는 커밋하지 않는다. 줄바꿈은 `.gitattributes`로 LF로 고정한다.

## 5. 진행 상황과 다음 작업

이 섹션은 작업 세션이 바뀌어도 이어서 진행할 수 있도록 유지한다. 작업을 끝낼 때마다 갱신한다.

### 완료
- 2026-11-02 (Windows, LMS 저장소의 `runtime/` 시절)
  - `lms-runtime` 실행 명령 (`lms_kernel/launch.py`)
  - 수동 검증 결과 (jupyter_server 2.21):
    - 토큰 없이 요청하면 403
    - 허용 origin에만 `Access-Control-Allow-Origin` 헤더가 붙음
    - `POST /api/kernels`로 커널 생성 201
    - `Authorization: token ...` 헤더로 인증하면 XSRF 검사가 면제되므로 `disable_check_xsrf`는 쓰지 않는다
- 2026-11-03 (WSL)
  - LMS 저장소의 `runtime/`을 git 기록과 함께 이 저장소로 분리. 패키지를 저장소 루트로 올림
  - 인터페이스 계약 사본 `docs/runtime-contract.md` (v0.1, 이후 v0.2로 갱신)
  - 개발 환경: anaconda Python 3.13.9로 `.venv` 생성, jupyter_server 2.21.1, ipykernel 7.4.0
  - **보안 수정**: Jupyter Server는 토큰 인증된 요청의 Origin 검사를 건너뛰어 `allow_origin`이 CORS 헤더에만 적용되고 있었다(토큰만 알면 다른 사이트에서 WebSocket 연결 가능). `lms_kernel/auth.py`의 `StrictOriginIdentityProvider`로 토큰이 있어도 Origin을 검사하도록 바꿨다
  - 통합 테스트 `tests/test_runtime_integration.py`: 토큰 없음 403, CORS 헤더 고정, 다른 origin REST 404 / WS 거부, 커널 생성 → WS로 실행 → `stream`·`execute_result` 수신
  - WSL2 localhost 포워딩 확인: Windows PowerShell에서 `localhost:<port>`로 REST 200, WebSocket 연결 성공

- 2026-11-03 (WSL) Colab 브리지
  - local 런타임 브라우저 확인은 LMS 세션이 마쳤다(https://lms.132-145-125-71.sslip.io, Windows Chrome/Edge)
  - Colab CLI 0.7.5 소스 검토와 실측 (결과는 3장 "Colab CLI 실측")
  - `lms-runtime --colab <session>` 구현: `lms_kernel/bridge.py`(tornado, 의존성 추가 없음), `lms_kernel/colab_session.py`
    - 계약 2장 경로만 중계하고 나머지는 404. 인증·origin·CORS·preflight는 local과 같다(다른 origin REST 404, WS 403)
    - 프록시 토큰 주입: REST는 헤더, WS는 쿼리. 로그에는 경로만 남긴다(쿼리의 토큰 제외)
    - 토큰 갱신: `sessions.json`을 15초마다 읽는다(CLI 호출 없음, `colab stop` 감지). 만료 5분 전, 또는 업스트림 401/403이면 `colab status -s`를 실행한다(30초 간격 제한)
    - 종료·장애: 세션이 없으면 REST 503(한국어 `message`), 연결이 안 되면 502, WS는 1011로 닫는다. 프록시가 ping을 받지 않으므로 WS가 열려 있는 동안 30초마다 REST로 커널을 확인한다(2회 실패 또는 404면 닫음)
    - WS는 서브프로토콜을 선택하지 않는다(기존 JSON 프로토콜). `colab_*` 메시지는 버린다
  - 테스트 `tests/test_colab_bridge.py`: 가짜 업스트림(Colab 프록시 방식으로 인증하는 Jupyter Server, `tests/fake_colab_proxy.py`)과 가짜 CLI(`tests/fake_colab_cli.py`)
  - 실측(T4): curl로 REST 403/200/404/preflight 204/커널 생성 201 확인. WS로 `print(1+1)`이 `2`를 반환함. `colab stop` 뒤 WS 1011, REST 503 확인

- 2026-11-03 (WSL) 계약 v0.2, 끊김 복구 실험, 자격증명 경고
  - `docs/runtime-contract.md`를 v0.2(LMS cbc9e32)로 갱신하고 `diff`로 원본과 같은지 확인했다
  - 브리지는 `session_id`를 포함해 LMS 토큰을 뺀 쿼리를 모두 Colab 쪽으로 넘긴다
  - 업스트림 재연결(B)을 기본값으로 정했다(3장 "WS 끊김")
  - 실험(T4)
    - 자연 끊김: A(브라우저가 재연결) 12회, B(브리지가 재연결) 12회, 9~60초짜리 실행. 끊김 0회, 출력 누락 0
    - 강제 끊김(30초 실행, 10초에 끊음): C-A 9회, C-B 6회. 중복 0, `execute_reply` 15회 모두 도착
    - 강제 끊김의 출력 누락: 15회 중 6회에서 끊는 순간의 1줄이 사라졌다
    - 재연결 시간: B 0.4~0.5초, A 즉시 재연결 시 첫 메시지까지 0.3~1.3초
  - `lms-runtime --colab`은 `~/.config/colab-cli` 권한이 느슨하면 `chmod 700` 경고를 출력한다(파일은 건드리지 않음). README 설치 단계에 같은 안내를 넣었다
  - googlecolab/google-colab-cli 이슈 초안 2개(로그의 자격증명, 서드파티 장시간 WS 문의)를 사용자에게 넘겼다. 제출은 사용자가 한다
  - 테스트: 끊었다 다시 붙는 TCP 중계로 A/B 무손실 확인, 재연결 실패 시 1011 확인, 진단 옵션, 권한 경고 (총 29개)

- 2026-11-03 (WSL) 응답 누락 재현 옵션
  - LMS 프론트에 응답 누락 대책이 들어갔다(LMS 95a346b): 셀이 응답을 기다리는 동안 5초마다 `GET /api/kernels/{id}`를 보고, 연속 두 번 idle이면 "결과 일부 누락"으로 끝낸다. 계약은 바뀌지 않았다
  - `--debug-drop-reply-once` 추가 (`lms_kernel/debug.py`)
    - local 모드: Jupyter Server의 `kernel_websocket_connection_class`를 바꾼다
    - Colab 모드: 브리지에서 메시지를 걸러 낸다
    - 버리는 기준은 메시지 순서가 아니라 부모 `msg_id`다
  - 테스트 `tests/test_debug_drop_reply.py`, bridge·launch 테스트
  - colab-bridge 브랜치를 main에 병합
- 2026-11-03 (WSL) local 런타임 오류 응답의 CORS 수정
  - 증상: 예전 런타임의 커널 id가 404로 돌아왔는데, 브라우저에는 CORS 오류로 보였다. 그래서 프론트가 새 커널을 만들지 못하고 "연결 실패"를 띄웠다
  - 원인: Jupyter Server는 CORS 헤더를 `prepare()`에서 붙인다. 오류가 나면 tornado `send_error()`가 `clear()`로 헤더를 지워서, 403·404 응답에 ACAO가 빠졌다
  - 수정: `lms_kernel/server.py`(`LMSServerApp`)가 허용 origin을 `tornado_settings["headers"]`에 넣어 모든 응답에 붙인다. `lms-runtime`은 `-m lms_kernel.server`로 띄운다. 회귀 테스트를 추가했다
  - 브라우저 확인(local + `--debug-drop-reply-once`)
    - 예전 커널 404 → 새 커널 생성
    - 첫 셀: 약 8초 뒤 "결과 일부 누락"으로 종료
    - 두 번째 셀: 정상

- 2026-11-03 (WSL) 계약 v0.3, 커널 헬퍼
  - `docs/runtime-contract.md`를 v0.3(LMS c70b100)으로 갱신하고 `diff`로 원본과 같은지 확인했다. 패키지 버전은 0.3.0이고, 의존성에 `packaging`을 추가했다
  - `lms_kernel.frontend`: `info`·`env`·`variables`·`module_tree` (계약 4.1~4.4)
    - torch/numpy는 학생이 이미 import했을 때만 `sys.modules`에서 본다. `env`만 torch가 설치돼 있으면 import한다
    - 학생 코드를 부르지 않는다
      - `repr`은 내장 스칼라 타입과 numpy 스칼라에만 쓴다
      - 컨테이너 길이는 기반 타입의 `__len__`으로 잰다
      - 타입 판별은 `isinstance` 대신 `issubclass(type(v))`
      - 긴 문자열은 `str[N]`, 아주 큰 int는 `int`로만 표시한다
  - `lms_viz`(최상위 패키지, 구현은 `lms_kernel.viz`): heatmap·line·scatter (계약 4.5)
    - 만들면 바로 표시하고 핸들을 돌려준다. 핸들은 `_ipython_display_`가 있어 마지막 줄에 와도 두 번 표시되지 않는다
    - line: `curve.append(step, train=..., val=...)`. 갱신은 0.2초 간격으로 묶어 보내고, 셀이 끝나면 `post_run_cell`에서 남은 갱신을 보낸다
    - 제한을 넘으면 heatmap은 잘라 내고, line·scatter는 첫 점과 끝 점을 넣어 고르게 다운샘플링한다
  - `--debug-drop-reply-once`를 `--help`에 보이게 하고, 프론트의 `info()` 호출이 대신 버려진다는 점을 적었다
  - 테스트 `tests/test_frontend.py`: 실제 ipykernel에 계약 4.1 형식으로 호출한다(torch 있음 / `sys.modules['torch']=None`으로 없음)
  - 계약 제안: ipykernel이 넣는 `open`이 `variables()`에 나온다. 제외 목록을 "`user_ns_hidden`에 있고 값이 그대로인 이름"(IPython `%who`와 같은 규칙)으로 바꾸자고 LMS 세션에 제안했다. v0.4에 반영됐다
- 2026-11-03 (WSL) 계약 v0.5
  - `docs/runtime-contract.md`를 v0.5(LMS b922d9e)로 갱신하고 `diff`로 원본과 같은지 확인했다
  - `variables()` 제외 규칙을 `user_ns_hidden` 방식(v0.4)으로 바꿨다. 새 커널에서 `open`이 빠지고, 학생이 `open = 1`로 덮어쓰면 다시 보이는 것을 테스트했다
  - `info()`의 `contract`를 `"0.5"`로 올렸다
  - 구현과 계약이 다른 점(고치지 않고 LMS 세션에 알림): 계약은 4,300자리를 넘는 int만 `int`로 표시하는데, 구현은 `bit_length() > 400`(약 120자리)부터 `int`로 표시한다
- 2026-11-03 (WSL) 계약 v0.6
  - `docs/runtime-contract.md`를 v0.6(LMS a28965c)으로 갱신하고 `diff`로 원본과 같은지 확인했다
  - 계약을 구현에 맞췄다: 큰 int는 `bit_length() > 400`이면 `int`, 120자를 넘는 summary는 120자에서 자르고 `…`를 붙인다
  - `info()`의 `contract`를 `"0.6"`으로 올렸다. 구현의 다른 부분은 바꾸지 않았다
- 2026-11-04 (WSL) 계약 v0.7, 유휴 커널 자동 종료
  - `docs/runtime-contract.md`를 v0.7(LMS d432eed)로 갱신하고 `diff`로 원본과 같은지 확인했다. `info()`의 `contract`는 `"0.7"`
  - `lms-runtime --idle-timeout <분>` (계약 2.1): 기본 120분, `0`이면 끈다. `MappingKernelManager`의 `cull_idle_timeout=분×60`, `cull_interval=300`, `cull_connected=True`, `cull_busy=False`. 기본값을 바꾸려면 계약 2.1을 먼저 고친다
    - local 런타임에만 적용된다. `--colab`과 함께 주면 적용되지 않는다는 안내만 출력한다(Colab 커널 종료는 Colab이 관리)
  - 테스트 `tests/test_idle_cull.py`: 실제 Jupyter Server에서 timeout만 3초로 줄여 확인한다. 유휴 커널 종료, WS가 붙어 있어도 종료, 실행 중인 커널은 유지
  - 채점 커널(계약 5장)은 프론트가 표준 IPython만으로 실행하므로 런타임 쪽 작업은 없다
- 2026-11-04 (WSL) root 계정 실행 허용
  - 증상: 일반 사용자 없이 root만 있는 WSL에서 `lms-runtime`을 실행하면 Jupyter Server가 "Running as root is not recommended"를 내고 종료한다. `--allow-root`는 `lms-runtime`이 받지 않는다
  - 결정: 막지 않는다. Jupyter의 root 거부는 공용 서버용 기본값이다. 이 런타임은 학생 본인 PC에서 본인 코드를 실행하고, WSL 일반 사용자도 `/mnt/c`의 Windows 파일에 접근할 수 있어 root로 늘어나는 위험은 배포판 손상 정도다. 외부 접근은 127.0.0.1·토큰·origin으로 막는다. 계정을 새로 만들고 다시 설치하게 하는 절차는 학생에게 부담이 크다
  - 구현: 실효 UID가 0이면 `--ServerApp.allow_root=True`를 붙이고 "root 권한으로 실행된다"는 안내 한 줄을 출력한다. Colab 모드는 Jupyter를 띄우지 않으므로 해당 없음
  - LMS 세션에 넘길 일: WSL 설치 안내에 "처음 실행할 때 사용자 이름·비밀번호를 만든다"를 분명히 적는다

- 2026-11-05 (WSL) Colab 유휴 종료 실측과 안내
  - 실측 결과는 3장 "유휴 종료와 컴퓨트 유닛 실측"에 적었다. v0.7의 커널 유휴 종료는 Colab 크레딧을 멈추지 못한다
  - `lms-runtime --colab` 시작 시 안내를 출력한다: Colab 정책에 따라 설정과 관계없이 종료될 수 있다는 점, 페이지를 닫거나 커널이 종료돼도 과금이 계속되므로 `colab stop -s <세션>`으로 끄라는 점
  - 사용자 결정: 로컬은 기본으로 자동 종료를 끈다. Colab은 기본으로 자동 종료(VM 반납)한다. 학생은 LMS 설정 화면에서 제어한다. 계약 2.1 개정이 먼저라 구현은 보류 중이다(다음 작업 0번)

- 2026-11-05 (WSL) 계약 v0.8, Colab 자동 반납
  - `docs/runtime-contract.md`를 v0.8(LMS 833577c)로 갱신하고 `diff`로 원본과 같은지 확인했다. `info()`의 `contract`는 `"0.8"`
  - `--idle-timeout` 기본값: local `0`(끔), colab 60분(`launch.py`의 `DEFAULT_*IDLE_TIMEOUT_MINUTES`)
  - Colab 자동 반납 `bridge.stop_when_idle`
    - 60초마다 업스트림 `GET /api/kernels`를 읽는다. busy 커널이 있거나, 커널 목록이 바뀌거나, `last_activity`가 바뀌면 타이머를 다시 시작한다
    - 업스트림 시각은 서로 비교만 하고 로컬 시계와 비교하지 않는다(WSL과 Colab VM의 시계 차이 무시). WS 연결은 활동으로 치지 않는다. 조회에 실패하면 타이머를 건드리지 않고 반납도 하지 않는다
    - 반납은 `ColabSession.stop()`(`colab stop -s <세션>`)으로 한다. 실패하면 경고를 출력하고 5분 뒤 다시 시도한다. 반납한 뒤 REST는 503이고, 열린 WS는 heartbeat(30초) 안에 1011로 닫힌다
  - 시작 안내: 과금 단위(VM), 자동 반납 시간, Colab 정책에 따른 종료 가능성. 반납하면 다시 시작하는 방법을 출력한다
  - 테스트: 가짜 CLI에 `stop` 추가. 유휴 반납과 503, busy 동안 대기(WS가 열려 있어도 반납), 활동 시 타이머 재시작, CLI 실패 시 재시도
  - 실측: 자동 반납, 크레딧 중지, 쉬는 커널의 `last_activity` 고정을 확인했다(3장)

- 2026-11-05 (WSL) torch 없는 환경의 테스트
  - `tests/test_frontend.py`: torch·numpy가 필요한 테스트는 `_require(...)`(find_spec)로 건너뛴다. torch 없음 테스트의 `env` 대상은 numpy에서 `packaging`(필수 의존성)으로 바꿨다
  - torch·numpy 없는 venv: 54 passed, 9 skipped. 전체 환경: 63 passed

- 2026-11-05 (WSL) CI, Colab CLI 버전 확인
  - GitHub Actions `.github/workflows/tests.yml`: Python 3.10/3.12 × (CPU torch 있음/없음), `pytest -q -rs`. Colab에는 접속하지 않는다
  - `lms-runtime --colab`이 시작할 때 CLI 버전을 확인한다. CLI를 실행하지 않고, 실행 파일(링크를 따라감)과 shebang 인터프리터의 venv에서 `google_colab_cli-*.dist-info/METADATA`를 읽는다. 0.7.5가 아니거나 확인하지 못하면 경고만 출력한다(`colab_session.PINNED_CLI_VERSION`)
  - `sessions.json` 형식이 다르면(JSON 아님, 목록이 dict가 아님, 세션에 url·token 없음) `SessionFormatError`로 알린다. 시작할 때는 안내를 출력하고 종료 1, 실행 중에는 REST 503과 안내 `message`. 세션이 아예 없으면 지금처럼 "종료됨"으로 처리한다

- 2026-11-05 (WSL) `--debug-drop-reply-once`가 첫 셀을 버리도록 수정
  - 지금까지는 프론트가 접속 직후 부르는 `info()`(silent)의 응답이 버려져서 첫 셀 누락이 재현되지 않았다. 이제 `execute_input`을 처음 보낸 실행(=silent가 아닌 첫 실행)을 대상으로 한다. 커널은 silent 요청에는 `execute_input`을 보내지 않는다
  - 브라우저 확인 절차(LMS 95a346b, "첫 셀: 약 8초 뒤 결과 일부 누락")는 원래 의도대로 다시 맞는다. LMS 세션에 알릴 것

- 2026-11-05 (WSL) Colab 커널 유실 원인 확인
  - 원인은 `header.session`과 `session_id`가 서로 다른 테스트 스크립트였다(3장). Colab CLI 소스(`jupyter_kernel_client` 0.9.0)도 비교했다: `POST /api/kernels {"name","path"}`, WS 헤더에 프록시 토큰과 식별 헤더, 60초 WS ping, 같은 session 값
  - 계약 제안(LMS 세션): Colab에서는 WS URL `session_id`와 메시지 `header.session`이 같아야 한다는 점을 계약 2장에 적는다. 지금 프론트는 이미 지킨다

- 2026-11-05 (WSL) Colab 커널에 헬퍼 복사
  - 브리지(`bridge.HelperInstaller`)는 시작할 때 표준 Contents API(`PUT /api/contents`)로 계약 4장 헬퍼 파일만 Colab VM에 복사한다: `lms_kernel/{__init__,frontend,viz}.py`, `lms_viz/__init__.py`. 대상은 `/env/python`이 있으면 거기, 없으면 Contents 루트(`/`)다. 시작할 때 실패하면 `POST /api/kernels` 직전에 다시 시도한다. 브라우저에는 `/api/contents`를 열지 않는다
  - 실측(T4): 루트로 복사됐다. 브리지 경유로 `info()`(lms_kernel 0.3.0, contract 0.8), `variables()`(torch Tensor 포함), `env()`가 동작했다. 학생이 `os.chdir('/content')`를 한 뒤에도 `import lms_viz`가 된다
  - 헬퍼 버전은 브리지를 실행한 `lms_kernel`과 항상 같다. 학생이 Colab에 따로 설치할 것은 없다
  - 테스트: 가짜 업스트림의 `root_dir`을 임시 폴더로 고정했다(저장소에 쓰지 않도록). 복사한 파일만으로 `python -I -S`에서 import와 `info()`가 되는지 확인한다. 편집 설치(editable)는 meta_path로 우선하므로 커널 안 import로는 확인할 수 없다

- 2026-11-05 (WSL) 계약 v0.9, 장시간 실행 재측정
  - `docs/runtime-contract.md`를 v0.9(LMS 781be50)로 갱신하고 `diff`로 원본과 같은지 확인했다. `info()`의 `contract`는 `"0.9"`. 2장 `header.session` 규칙과 4장 Colab 헬퍼 복사는 이미 구현과 같다
  - LMS 세션 질문(11-03 메시지 누락 측정이 session 불일치 스크립트였는지)에 답하려고 재측정했다. 결과는 3장 "WS 끊김". 실험 스크립트는 `scripts/colab_longrun.py`로 남긴다(pytest 대상 아님)
  - 사용: 576.13 CU 남음. 세션 `lr`은 `colab stop`으로 반납했다(사용률 0.00/hr, 할당 0)

- 2026-11-06 (WSL) 계약 v0.10: 런타임 정보, Colab 사용량, 리소스
  - `docs/runtime-contract.md`를 v0.10(LMS 5610365)으로 갱신하고 `diff`로 원본과 같은지 확인했다. 패키지 버전 0.4.0, `info()`의 `contract`는 `"0.10"`
  - `GET /lms/runtime`(2.2, `runtime_info.py`): local은 `server.RuntimeInfoHandler`(Jupyter `APIHandler`라 토큰·Origin·CORS가 `/api/kernels`와 같다), 브리지는 `bridge.RuntimeInfoHandler`가 메모리의 세션 정보로 답한다(CLI·업스트림 호출 없음). `machine`은 `accelerator`(`NONE`→`CPU`)
  - `GET /lms/colab/usage`(2.3, 브리지만, `colab_usage.py`): `ColabSession.cli_output()`으로 `colab usage`·`colab sessions`를 실행하고 `UsageCache`가 30초 캐시한다(실패는 캐시하지 않음, 동시 요청은 한 번만 실행). 해석 못 한 명령의 출력은 `raw.usage`/`raw.sessions`(앞뒤 공백 제거, 4,000자, 토큰 모양 문자열 가림). CLI 실패·30초 초과는 502 `{"message"}`. local은 404
  - `resources()`(4.6, `frontend.py`): `nvidia-smi`(5초 제한, MiB→바이트, `[N/A]`→null), psutil이 없으면 `/proc/meminfo`(used=total−available)와 `percent: null`, `shutil.disk_usage(os.getcwd())`. torch·numpy를 import하지 않는다. 헬퍼 복사 목록은 그대로다
  - 테스트: 파서 단위 테스트(`tests/test_colab_usage.py`), 가짜 CLI에 `usage`·`sessions` 추가, 브리지·local 경로의 인증·Origin·preflight·405, 캐시, 502, 가짜 `nvidia-smi`(정상·실패·시간 초과), psutil 없음, torch 미import
  - 실측(T4): `/lms/runtime` 1ms 미만, `/lms/colab/usage` 첫 호출 1.8~3.3초·캐시 1ms 미만, 새 커널의 첫 `resources()` 1.7초·두 번째 0.2초, Tesla T4 16106127360바이트, torch 미import. 디스크 값의 의미는 3장

- 2026-11-07 (WSL) Ctrl+C 두 번 종료, 포트 고정, ipywidgets
  - 증상: 학생이 터미널에서 Token을 드래그해 Ctrl+C로 복사하다가 선택이 풀리면 SIGINT가 가서 런타임이 꺼졌다. local은 SIGINT가 프로세스 그룹 전체에 가고, `subprocess.run`이 0.25초 뒤 Jupyter Server를 강제 종료했다(Jupyter 자체의 y/n 확인도 소용없었다)
  - 수정: `launch.InterruptGate`. 첫 Ctrl+C는 안내(5초 안에 한 번 더, Ctrl+Shift+C·오른쪽 클릭으로 복사)만 하고, 5초 안의 두 번째에 종료한다
    - local: 자식 서버는 `--LMSServerApp.ignore_sigint=True`(`server.py`)로 SIGINT를 무시하고, `run_local()`이 SIGTERM으로 끈다(15초 뒤 SIGKILL). 커널은 jupyter_client가 새 세션으로 띄우므로 Ctrl+C가 실행 중인 셀을 중단하지 않는다. `lms-runtime`이 SIGTERM·SIGHUP을 받아도 자식을 끈다
    - colab: `loop.add_signal_handler(SIGINT)`. 등록 정보 출력 전의 Ctrl+C는 지금처럼 바로 종료한다
  - Jupyter가 포트가 사용 중이면 다음 포트로 옮겨서, 출력한 URL과 실제 포트가 달라질 수 있었다. `--ServerApp.port_retries=0`으로 막고, 서버가 오류로 끝나면 한국어 안내를 출력한다
  - 필수 의존성에 `ipywidgets>=8` 추가: `tqdm.auto`(transformers·huggingface_hub)의 "IProgress not found" 경고를 없애고 위젯 진행 막대를 쓰게 한다. LMS 화면이 위젯 8.x 메시지를 처리한다. **Colab(2026-11-06 CPU)에는 ipywidgets 7.7.1**(`__protocol_version__` 2.1.0), widgetsnbextension 3.6.10, ipykernel 6.17.1이 있다. 런타임은 Colab에 패키지를 설치하지 않으므로 Colab의 위젯 표시는 LMS 세션이 확인한다. 계약 0.11에 반영됐다(아래)
  - 테스트: `tests/test_interrupt.py`(프로세스 그룹에 SIGINT: 한 번이면 서버·커널 유지, 5초 지나면 다시 첫 번째, 두 번이면 종료 0·포트 닫힘·커널 종료), colab 모드 같은 시험, `build_command` 인자

- 2026-11-07 (WSL) 계약 v0.11
  - `docs/runtime-contract.md`를 v0.11(LMS 0dabff6)로 갱신하고 `diff`로 원본과 같은지 확인했다. 패키지 버전 0.5.0, `info()`의 `contract`는 `"0.11"`
  - 4장 위젯: local은 `ipywidgets>=8`(이미 필수 의존성), Colab은 이미지 버전(7.7.1). LMS가 7.7.1·ipykernel 6.17.1 실제 커널로 tqdm 메시지를 확인했다. Colab 브라우저에서 다운로드 막대가 움직이는지는 아직 확인하지 않았다(다음 작업 2번에 포함)

- 2026-11-07 (WSL) README Colab CLI 설치: root 계정에서 `colab`을 못 찾는 문제
  - Ubuntu root의 `~/.profile`에는 `~/.local/bin`을 PATH에 넣는 코드가 없다(`/etc/skel/.profile`에만 있다). 그래서 `source ~/.profile`로는 root만 쓰는 WSL에서 PATH가 바뀌지 않았다
  - README는 `~/.bashrc`에 PATH 줄을 한 번만 추가하고(grep으로 중복 방지) 현재 셸에서 `export`한다. root 형태의 임시 HOME에서 기존 단계 실패, 새 단계 성공, 새 로그인 셸 유지, 중복 없음을 확인했다

- 2026-11-07 (WSL) 설치 스크립트 `install.sh`
  - `curl -fsSL https://raw.githubusercontent.com/hongdune/LMS_tutorial/main/install.sh | bash [-s -- --colab --origin URL]`. 저장소 clone 없이 GitHub 아카이브(`--ref`, 기본 main)를 `~/.lms-runtime/venv`에 설치하고, `--colab`이면 `~/.colab-cli`에 CLI 0.7.5(Python 3.12 이상), `~/.config/colab-cli` 권한 700, `~/.local/bin` 링크와 `~/.bashrc`(zsh면 `~/.zshrc`) PATH 한 줄. 다시 실행하면 lms-kernel만 올린다. 스크립트 본문은 `main()` 안에 있어서 다운로드가 중간에 끊기면 아무것도 실행하지 않는다
  - Python이 없거나 venv 모듈이 없으면(`ensurepip` import 실패) `apt install pythonX.Y-venv` 등 안내 후 종료 1. root가 아니면 `sudo `를 붙여 안내한다
  - 실측: root 형태 임시 HOME에서 `--colab` 전체 설치 48초, 새 로그인 셸에서 두 명령 인식, 재실행 시 중복 없음, 설치된 런타임 403 응답, venv 없는 Python 안내
  - 테스트 `tests/test_install.py`: 이 체크아웃을 `--source`로 설치(네트워크 필요), 재실행, venv 없음 안내, 잘못된 옵션, CLI 버전 고정값이 `PINNED_CLI_VERSION`과 같은지
  - `PINNED_CLI_VERSION`을 바꾸면 `install.sh`의 `COLAB_CLI_VERSION`도 같이 바꾼다(테스트가 잡는다)

- 2026-11-07 (WSL) 계약 v0.12: 연결 링크
  - `docs/runtime-contract.md`를 v0.12(LMS 99b9f9a)로 갱신하고 `diff`로 원본과 같은지 확인했다. 패키지 버전 0.6.0, `info()`의 `contract`는 `"0.12"`
  - 2.4 연결 링크: 학생이 `--origin`을 줬을 때만 URL·Token 아래에 `{origin}/runtime/connect#url=…&token=…`(`quote(v, safe="")`, origin 끝 `/`는 뗌)를 출력한다. `--origin` 기본값(`http://localhost:3000`)은 그대로지만 링크는 출력하지 않는다(`launch.connect_link`, `args.origin_given`). local·colab 모두
  - 2장 토큰 없는 실행 여부 확인(403 + ACAO)은 이미 그렇게 동작한다(bd02413 때 실측). 4.2의 "런타임이 낮을 때만 안내"는 프론트 쪽 변경
  - `install.sh`는 `--origin`을 받았으면 "연결 링크를 Ctrl+클릭" 안내를 출력한다

- 2026-11-07 (WSL) Colab 커널 유실 조사, 브리지 0.6.1
  - LMS 세션 요청 ①~④에 대한 조사와 구현. 결과는 3장 "런타임 컨테이너 재시작"
  - 업스트림 WS를 열기 전에 REST로 커널을 확인한다. 404인 커널은 기억해서 다시 묻지 않는다(`bridge.RuntimeWatch.gone`)
  - ① 프록시 수준 404(빈 본문)·401·403이면 CLI로 프록시 URL/토큰을 다시 받아 한 번 더 시도한다. Jupyter의 404는 그대로 넘긴다(CLI 호출 없음). 재시도 뒤에도 프록시 404면 502
  - ② 첫 연결도 재시도한다. 간격 0, 1, 2, 4, 8초, 최대 5회. 커널이 404면 바로 멈춘다. CLI 생존 확인(`colab status`)은 120초에 한 번으로 줄였다(`LIVENESS_INTERVAL`, 사건 때 30초마다 7분간 실행됐다). 커널이 없어서 닫은 WS는 생존 확인을 하지 않는다
  - ③ 업스트림 오류는 상태 코드와 본문 앞 200자를 로그에 남긴다(`body_head`: 프록시 토큰과 토큰 모양 문자열 가림, HTML 태그 제거). WS 예외는 URL에 토큰이 있으므로 `str(e)`를 쓰지 않는다
  - ④ 브리지가 알던 커널이 사라지면 `colab_diag.snapshot`으로 컨테이너 시작 시각, OOM 횟수, 커널 메모리 최고치/한도, VM 가용 메모리를 한 줄로 남긴다(30초에 한 번, CLI 호출 없음). 컨테이너 시작 시각이 바뀌었으면 학생 터미널에 "Colab 런타임이 재시작되었습니다…"(OOM 여부 포함)를 출력한다
  - 커널을 만들기 전에 헬퍼 파일이 있는지 확인하고 없으면 다시 복사한다(컨테이너 재시작으로 파일시스템이 초기화됨)
  - 가짜 업스트림도 실제 프록시처럼 잘못된 토큰에 빈 본문 404를 준다
  - 테스트: Jupyter 404 통과(CLI 없음), 프록시 404 재시도 후 502와 생존 확인 제한, 첫 연결 재시도, 없는 커널 WS(업스트림 WS 시도 0회, 두 번째는 Colab에 묻지 않음), 가짜 procfs로 컨테이너 재시작 감지·헬퍼 재복사, 진단 파서 단위 테스트(`tests/test_colab_diag.py`)
  - 실측(T4, 세션 `lms`): 위 3장 실험, 브리지 경유 실행·커널 유실 진단 로그(실제 값), 없는 커널 WS 0.16초 1011·재시작 없음, CLI 호출 0회

- 2026-12-17 (WSL) Colab CLI 업데이트 알림 끄기
  - 배경: CLI가 `colab update`를 안내한다. 사용자가 WSL에서 0.8.1로 올리자 OS 키링이 없어 명령마다 "Could not save the OAuth token to the OS keyring" 경고가 나왔다. 0.7.5로 되돌렸다
  - `install.sh --colab`(`disable_update_check`)이 `~/.config/colab-cli/settings.json`에 `"enable_update_check": false`를 더한다. 다른 설정과 이미 있는 값은 유지하고, JSON 객체로 읽을 수 없으면 건드리지 않고 안내만 한다. 어느 경우에도 설치는 계속된다
  - **한계**: CLI는 하루 한 번 PyPI를 확인한 뒤 기본값까지 저장한다. 그래서 CLI를 쓴 적이 있는 PC에는 사용자가 고르지 않았어도 `true`가 있고, 설치 스크립트는 바꾸지 않는다(끄는 방법만 출력). `true`가 기본값인지 사용자의 선택인지 파일로는 구분할 수 없다
  - 테스트: 파일 없음, 다른 설정 있음, 키 있음(true/false), 깨진 JSON(빈 파일·배열·잘못된 인코딩 포함)
  - 실측(0.7.5, 임시 HOME, `colab status`): 설정이 없으면 PyPI 확인 알림과 캐시된 알림이 모두 나오고, 끄면 `latest_version`이 0.8.1이어도 나오지 않는다
  - 0.8.1 참고(T4, 사용자 WSL): 브리지 연결과 헬퍼 설치가 됐고, `colab usage`와 `colab stop`은 다시 로그인하지 않고 동작했다. 유휴 자동 반납과 긴 실행은 확인하지 않았다. 고정 버전을 올릴 때 이 둘과 키링 경고를 먼저 확인한다

### 다음 작업 (WSL, 우선순위 순)
1. **googlecolab 이슈 초안: 없는 커널로 WS를 열면 컨테이너가 재시작된다**(3장 "런타임 컨테이너 재시작"). 재현 스크립트(직접 연결, 공식 클라이언트 흉내 없음)와 시각을 붙여 사용자에게 넘긴다. 제출은 사용자가 한다
2. **Colab 브라우저 확인**: https://lms.132-145-125-71.sslip.io/courses/transformer/1 과 `/runtime-test`에서 `lms-runtime --colab` URL/Token으로 확인한다. GPT·BERT 코스에서 모델 다운로드 진행 막대(ipywidgets 7.7.1)가 움직이는지도 본다
3. **LMS 세션에 재측정 결과 전달**: 3장 "WS 끊김"의 재측정 요약을 보낸다(첫 연결 재시도는 0.6.1에 들어갔다). "베타" 표시와 googlecolab 문의 정리는 LMS 세션이 정한다
4. **v0.10 브라우저 확인**: LMS 런타임 상태 화면에서 local·Colab 각각 `/lms/runtime`, Colab 사용량 "조회", `resources()` 표시를 확인한다

개선 후보 (2026-11-03 정리, 우선순위 순. 계약을 건드리는 것은 LMS 세션과 먼저 합의한다)
7. **CI 간헐 실패 추적**: `test_idle_stop_waits_for_busy_kernel_and_open_websocket_does_not_count`가 py3.10 러너에서 새 커널이 60초 동안 `kernel_info_request`에 답하지 않아 실패한 적이 있다(7833929, 다음 커밋에서는 통과). 원인 미확인. 실패하면 메시지(공개 annotation)에 가짜 업스트림의 커널 상태와 로그 줄이 실리므로(86c89b6) 그것으로 원인을 본다
8. **googlecolab 이슈 후속**: 사용자가 제출한 두 이슈(로그의 자격증명, 서드파티 장시간 WS)의 URL을 3장에 적고, 답변에 따라 colab.log 경고와 WS 끊김 대책을 갱신한다
