# LMS ↔ 학생 런타임 인터페이스 계약

- 버전: **0.15** (2026-12-24)
- 원본: `hongdune/LMS`의 `docs/runtime-contract.md`. `hongdune/LMS_tutorial`에는 같은 내용의 사본을 둔다.
- 변경 절차: 내용을 바꾸면 버전을 올리고 아래 변경 기록에 한 줄을 남긴 뒤, 두 저장소의 파일을 **같은 내용으로** 갱신한다. 한쪽만 바뀐 상태로 커밋하지 않는다.
- "결정 대기"로 표시한 항목은 한쪽에서 임의로 정하지 않는다. 정할 때는 이 문서부터 고친다.

## 1. 역할

| 쪽 | 저장소 | 책임 |
|---|---|---|
| LMS (프론트엔드) | LMS | 런타임 URL·토큰 입력과 보관, 커널 생성·재접속, 코드 실행 요청, 출력 렌더링, 채점 오케스트레이션 |
| LMS (중앙 서버) | LMS | 세션 키 `(user_id, course_id) → (kernel_id, runtime_kind)` 저장. **런타임에 직접 접속하지 않는다** |
| 학생 런타임 | LMS_tutorial | Jupyter Server 실행, 커널 안 헬퍼(`lms_kernel`) 제공, Colab 브리지 |

## 2. 연결

- 학생 런타임은 **표준 Jupyter Server API**만 노출한다. 프론트는 아래 경로만 사용한다.
  - REST: `GET/POST /api/kernels`, `GET/DELETE /api/kernels/{id}`, `POST /api/kernels/{id}/interrupt`, `POST /api/kernels/{id}/restart`, `GET /api/kernelspecs`
  - LMS 확장(읽기 전용, v0.10): `GET /lms/runtime`(2.2), `GET /lms/colab/usage`(2.3). Jupyter 표준 경로가 아니지만 인증·Origin·CORS 규칙은 아래와 같다
  - WebSocket: `/api/kernels/{id}/channels` (Jupyter 메시지 프로토콜 v5)
    - 런타임은 WebSocket 서브프로토콜(`v1.kernel.websocket.jupyter.org`)을 선택하지 않을 수 있다. 프론트는 서브프로토콜 없는 기존 JSON 방식도 지원해야 한다(`@jupyterlab/services`는 기본 지원).
    - 프론트는 끊긴 WebSocket을 같은 `session_id` 쿼리로 다시 연결한다. 런타임(브리지 포함)은 `session_id`를 그대로 전달해, Jupyter Server가 끊긴 동안 쌓인 메시지를 재전송할 수 있게 한다.
    - 같은 연결에서 보내는 메시지의 `header.session`은 WebSocket URL의 `session_id`와 같아야 한다. Colab 프록시는 둘이 다르면 약 0.2초 뒤 연결을 끊는다. `@jupyterlab/services`는 하나의 클라이언트 id를 둘 다에 쓰므로 프론트는 이미 지킨다. 메시지를 직접 만드는 코드(테스트 스크립트 포함)도 이 규칙을 따른다.
- 등록 정보는 **URL + 토큰** 두 값이다. `lms-runtime`이 시작할 때 터미널에 출력하고, 학생이 연결 링크(2.4)를 열거나 LMS 화면에 직접 입력한다.
  - URL: `http://127.0.0.1:<port>` (기본 포트 8888). 학생 PC 기준이며, WSL에서는 Windows 브라우저가 `localhost` 포워딩으로 접근한다.
  - 토큰: 실행할 때마다 새로 만든 무작위 문자열 (`secrets.token_urlsafe(32)`).
- 인증
  - REST: `Authorization: token <토큰>` 헤더. 이 방식은 XSRF 검사가 면제되므로 `disable_check_xsrf`를 켜지 않는다.
  - WebSocket: 브라우저는 WS에 헤더를 붙일 수 없으므로 `?token=<토큰>` 쿼리 파라미터를 쓴다(`@jupyterlab/services`의 기본 동작).
- origin 제한: 런타임은 `--origin <LMS 프론트엔드 origin>`으로 실행한다. 1단계에서는 OCI의 프론트엔드 주소다(예: `http://<OCI 주소>:3000`). 값은 브라우저가 보내는 `Origin` 헤더와 **정확히 일치**해야 한다(스킴·호스트·포트, 끝의 `/` 없음).
  - `Access-Control-Allow-Origin`은 항상 이 값으로 고정해서 응답한다.
  - Jupyter Server는 기본적으로 토큰 인증된 요청의 Origin 검사를 건너뛴다. 그래서 런타임은 `StrictOriginIdentityProvider`로 **토큰이 있어도 Origin을 검사**한다. 다른 origin에서 온 REST 요청은 404, WebSocket 연결은 거부된다. `Origin` 헤더가 없는 요청(스크립트·CLI)은 허용된다.
- 바인딩: 런타임은 `127.0.0.1`에만 바인딩한다. `0.0.0.0`으로 열지 않는다.
- 토큰 취급: 토큰은 브라우저 저장소에만 둔다. 중앙 서버로 보내지 않고, 양쪽 모두 로그에 남기지 않는다(런타임 시작 시 터미널 출력은 예외, 연결 링크 포함).
- 실행 여부 확인(v0.12): 프론트는 토큰 없이 `GET http://127.0.0.1:<port>/api/kernels`를 보내 런타임이 떠 있는지 본다. 떠 있고 `--origin`이 맞으면 `403`과 이 사이트의 `Access-Control-Allow-Origin`이 온다(local·브리지 모두, LMS_tutorial 실측). 꺼져 있을 때와 `--origin`이 틀릴 때는 브라우저에서 둘 다 네트워크 오류로 보이므로 프론트는 두 원인을 함께 안내한다.

### 2.1 유휴 종료 (구현: LMS_tutorial)

- `lms-runtime --idle-timeout <분>`. `0`이면 끈다. 기본값은 런타임 종류별로 다르다.
  - **local**: 기본 `0`(끔). 값을 주면 Jupyter Server가 커널을 종료한다: `MappingKernelManager.cull_idle_timeout=분×60`, `cull_interval=300`, `cull_connected=True`(탭을 열어 둔 채 떠난 경우도 종료), `cull_busy=False`(실행 중인 커널은 종료하지 않음).
  - **colab**(`--colab`): 기본 60분. 브리지가 중계하는 모든 커널이 그 시간 동안 idle이면 `colab stop -s <세션>`으로 **VM을 반납**한다. 실행 중(busy)인 커널이 있으면 반납하지 않는다. WebSocket 연결 여부는 따지지 않는다. 반납한 뒤에는 3장처럼 REST `503`, WebSocket `1011`로 응답한다.
  - Colab은 커널이 아니라 VM 할당 단위로 과금하므로 커널 종료로는 컴퓨트 유닛이 줄지 않는다(변경 기록 0.8의 실측). 그래서 Colab 모드는 커널 대신 VM을 반납한다.
- 학생 설정: 런타임은 표준 Jupyter API만 노출한다는 원칙(2장)을 지킨다. LMS 런타임 설정 화면에서 학생이 자동 종료 시간을 고르면, 그 값을 넣은 실행 명령(예: `lms-runtime --origin ... --colab <세션> --idle-timeout 60`)을 보여 주고 복사하게 한다. 런타임을 다시 시작해야 적용된다.
  - 채택하지 않은 대안: 실행 중에 값을 바꾸는 설정용 경로. 표준 API 밖의 쓰기 경로라 인증·Origin 규칙, 설정 저장, Jupyter Server와 브리지 양쪽 구현이 필요하다. 학생이 대개 한 번 정하는 값이라 이득이 작다고 판단했다. 채택하려면 이 절에 경로와 인증을 먼저 정한다.
- 프론트의 처리(구현됨): 저장된 커널 id가 `/api/kernels/{id}`에서 404이면 새 커널을 만들고 "이전 커널이 종료되었다"는 복구 안내를 띄운다. 열려 있던 페이지에서 커널이 사라지면 상태가 `disconnected`가 되고, "새 커널 시작" 버튼으로 이어 간다. Colab 반납 뒤에는 503의 `message`를 그대로 보여 준다.

### 2.2 런타임 정보 — `GET /lms/runtime` (v0.10, 구현: LMS_tutorial)

브라우저는 local과 Colab 브리지를 URL로 구분할 수 없다(둘 다 `127.0.0.1`). 그래서 런타임이 자기 종류를 알려 준다. 프론트는 연결 직후 한 번 부르고 결과를 기억한다.

```json
{"version": 1, "kind": "local", "lms_runtime": "0.4.0", "contract": "0.10", "colab": null}
{"version": 1, "kind": "colab", "lms_runtime": "0.4.0", "contract": "0.10",
 "colab": {"session": "<--colab 세션 이름>", "machine": "T4"}}
```

- 인증·Origin·CORS는 2장의 REST와 같다(`Authorization: token`, `StrictOriginIdentityProvider`, 고정 `Access-Control-Allow-Origin`). Jupyter Server 확장 핸들러(`JupyterHandler`)로 만들면 그대로 적용된다.
- 응답은 빨라야 한다(1초 이내). Colab CLI를 부르지 않는다. `machine`은 브리지가 이미 아는 경우만 채우고 모르면 `null`이다.
- 프론트 처리(구현됨): `404`이면 0.10 이전 런타임으로 보고 "알 수 없음"으로 표시하며 Colab 항목을 숨긴다. `kind`가 `colab`일 때만 2.3을 부른다. 중앙 서버에 기록하는 `runtime_kind`도 이 값으로 정한다(3장).

### 2.3 Colab 사용량 — `GET /lms/colab/usage` (v0.10, 구현: LMS_tutorial)

`--colab` 브리지에만 있다. local 런타임은 `404`. 브리지가 학생 PC에서 `colab usage`와 `colab sessions`를 실행해 결과를 돌려준다. 중앙 서버는 이 값을 받지 않는다.

```json
{
  "version": 1,
  "checked_at": "2026-11-05T12:00:00Z",
  "balance": 576.13,
  "rate_per_hour": 1.15,
  "sessions": [
    {"name": "lms-abc", "machine": "T4", "current": true},
    {"name": null, "machine": "A100", "current": false}
  ],
  "raw": null
}
```

- `checked_at`: 브리지가 CLI를 실행한 시각(UTC ISO 8601, 캐시된 응답이면 그 시각). 프론트는 없어도 동작한다.
- `balance`: 남은 컴퓨트 유닛. `rate_per_hour`: 시간당 컴퓨트 유닛(0.8의 실측 값 `1.15/hr`와 같은 값, 원천은 CLI의 `consumptionRateHourly`, VM 반납 뒤 `0.00`). `sessions`: 이 계정에서 켜져 있는 모든 할당, `current`는 이 브리지가 쓰는 세션. `name`은 서버에는 있지만 이 PC의 Colab CLI가 모르는 할당(CLI 표시 `[?]`)이면 `null`. `machine`은 CLI 표기 그대로(`T4`, `A100`, `CPU` …, `/lms/runtime`의 `colab.machine`도 같다). 세션이 없으면 `[]`.
- Colab CLI 출력 형식은 계약 밖이다(CLI 버전에 따라 바뀔 수 있다). 브리지가 해석하지 못한 값은 `null`로 두고, 그 명령의 출력 원문(앞뒤 공백 제거, 4,000자까지)을 `raw`의 같은 이름 칸에 넣는다. 해석한 명령의 칸은 `null`이고, 모두 해석했으면 `raw` 자체가 `null`. 참고로 Colab CLI 0.7.5의 출력(LMS_tutorial 2026-11-06 실측): `colab usage`는 `Current balance: 576.13 compute units` / `Usage rate: 1.15/hr` / `Active assignments: 1` 세 줄, `colab sessions`는 할당마다 `[이름] <id> | Hardware: T4 | Shape: Standard | Variant: GPU`, 없으면 `[colab] No active sessions found on server.` 원문에 토큰·자격증명이 섞이지 않게 한다.
- 브리지는 결과를 30초 동안 캐시한다(`colab sessions`는 서버 동기화·토큰 갱신·사라진 세션 정리를 함께 하므로 자주 부르지 않는다). 프론트는 학생이 "조회"를 누를 때만 부르고 주기적으로 부르지 않는다. 브리지는 CLI가 30초 안에 끝나지 않으면 502로 답하고, 프론트는 40초까지 기다린다.
- CLI 실행이 실패하거나 시간을 넘기면 `502`, 본문 `{"message": "<한국어 안내>"}`(3장 오류 형식). VM을 반납한 뒤(2.1)에도 이 경로는 동작한다(계정 단위 정보라서).

### 2.4 연결 링크 (v0.12, 구현: 양쪽)

토큰을 드래그해 복사하는 대신 링크를 열어 등록한다(복사하려다 Ctrl+C로 런타임을 끄는 일을 막는다).

- 런타임: `--origin`이 주어지면 URL·Token 출력 아래에 한 줄을 더 출력한다. URL·Token 출력은 그대로 둔다.
  ```
  {origin}/runtime/connect#url={URL}&token={토큰}
  ```
  - 경로는 `/runtime/connect`로 고정. 파라미터는 `url`, `token` 두 개이며 **`#` 뒤(fragment)**에 둔다. 값은 퍼센트 인코딩한다(Python `urllib.parse.quote(v, safe="")`). 예: `#url=http%3A%2F%2F127.0.0.1%3A8888&token=...`
  - `url`은 등록 URL 그대로(`http://127.0.0.1:<port>`, 끝 `/` 없음). 런타임 종류(local/colab)는 넣지 않는다(프론트가 연결 뒤 `/lms/runtime`으로 안다).
  - `--origin`이 없으면 링크를 출력하지 않는다.
- 프론트(`/runtime/connect`, 로그인 불필요)
  - 페이지를 열면 fragment에서 `url`·`token`을 읽고, **네트워크 요청을 보내기 전에** `history.replaceState`로 fragment를 지운다(주소창·방문 기록에 토큰을 남기지 않음).
  - 허용 조건: `url`이 `http:` 스킴, 호스트 `127.0.0.1` 또는 `localhost`, 포트 명시, 경로·쿼리·사용자 정보 없음. `token`은 공백 없는 ASCII 1~512자. 어긋나면 등록하지 않고 이유를 보여 준다(다른 곳에서 만든 링크로 학생 브라우저가 낯선 서버에 붙지 않게).
  - 통과하면 기존 등록을 덮어쓰고(토큰은 실행마다 바뀌므로), `/lms/runtime`으로 연결을 확인해 결과를 보여 준다. 다른 LMS 탭에도 바로 반영된다.
- 보안 근거: fragment는 HTTP 요청에도 Referer에도 실리지 않으므로 중앙 서버 로그에 토큰이 남지 않는다. 터미널에 토큰이 보이는 것은 기존과 같다.

## 3. 런타임 종류

중앙 서버에는 커널 id와 종류만 저장한다(URL·토큰은 저장하지 않는다). 종류는 2.2의 `kind`가 `colab`이면 `colab`, 아니면 URL 호스트로 정한다: `localhost`·`127.0.0.1`이면 `local`, 그 밖은 `remote`(v0.10. 그 전에는 Colab 브리지도 `local`로 기록됐다).

- `local`: 학생 PC의 `lms-runtime`.
- `colab`: 학생 PC의 `lms-runtime --colab <session>`이 연 로컬 브리지. 프론트 입장에서 `local`과 같은 URL + 토큰이며, 2장의 경로를 그대로 중계한다.
  - Colab 런타임은 예고 없이 종료될 수 있다. 브리지는 이를 커널 `dead` 또는 REST 오류로 드러내고, 프론트는 2.4의 복구 흐름으로 처리한다.
  - 오류 형식: Colab 런타임이 종료됐으면 REST `503`, 브리지가 Colab에 연결할 수 없으면 `502`. 본문은 `{"message": "<한국어 안내>"}`이며 프론트는 `message`를 그대로 보여 준다. 열려 있던 WebSocket은 코드 `1011`로 닫는다.
  - `colab stop` 직후 최대 약 15초 동안은 런타임이 정상처럼 응답할 수 있다(브리지가 세션 상태를 주기적으로 확인하는 간격).
  - Colab 전용 메시지(`colab_request` 등)는 1단계에서 브리지가 버리거나 무시한다.
- `remote`: 연구실 GPU 서버 등. 2장의 규칙을 그대로 따르는 Jupyter Server. (1단계 범위 밖)

## 4. 커널 안 헬퍼 (`lms_kernel`)

- 학생 런타임의 커널 환경에는 `lms_kernel` 패키지가 설치되어 있어야 한다. 프론트가 부르는 함수는 모두 `lms_kernel.frontend` 모듈에 둔다.
- 위젯(v0.11): local 런타임은 `ipywidgets>=8`을 함께 설치한다. 없으면 `tqdm.auto`가 "IProgress not found" 경고를 내고 텍스트 막대로 바뀐다. Colab 런타임의 위젯 버전은 Colab 이미지를 따른다(2026-11 기준 7.7.1). 프론트는 comm 대상 `jupyter.widget`의 `comm_open`(`data.state`)과 `comm_msg`(`method`: `update`·`echo_update`)만 쓰고 모델 버전은 보지 않으므로 둘 다 그린다(7.7.1의 tqdm 메시지는 LMS에서 실제 ipykernel 6.17.1로 확인, 2026-11-06).
- Colab(`--colab`): 브리지가 시작할 때 표준 Contents API로 헬퍼 파일(`lms_kernel/{__init__,frontend,viz}.py`, `lms_viz/__init__.py`)만 Colab VM에 복사한다. 그래서 Colab 커널의 헬퍼 버전은 항상 브리지와 같다. 브라우저 쪽에는 `/api/contents`를 열지 않는다(2장의 경로 목록 그대로).
- 학생 네임스페이스에 이름을 남기지 않는다. 헬퍼가 어쩔 수 없이 이름을 만들어야 하면 `_lms_` 접두사를 쓴다.

### 4.1 호출 방식 (인스펙터·환경 점검·버전 확인)

프론트는 빈 코드와 `user_expressions`로 헬퍼를 부른다.

```json
{
  "code": "",
  "silent": true,
  "store_history": false,
  "user_expressions": {"r": "__import__('lms_kernel.frontend').frontend.variables()"}
}
```

- `__import__`로 부르므로 학생 네임스페이스에 `import` 이름이 생기지 않는다. `silent`이므로 실행 카운터·히스토리·출력이 생기지 않는다.
- 헬퍼 함수는 `_repr_json_()`을 가진 객체를 반환한다. 결과는 `execute_reply`의 `user_expressions.r.data["application/json"]`으로 온다.
- 헬퍼가 예외를 내면 `user_expressions.r`은 `{"status": "error", "ename", "evalue", "traceback"}`이다. `lms_kernel`이 없으면 `ModuleNotFoundError`가 오며, 프론트는 설치 안내(온보딩)로 보낸다.
- 인자는 프론트가 `JSON.stringify`로 만든 문자열·숫자·문자열 배열만 쓴다. 이 값은 파이썬 리터럴로도 유효하다.
- JSON 값에 `NaN`·`Infinity`는 쓰지 않는다(`null`로 바꾼다). 모든 결과 객체에는 `"version": 1`(스키마 버전)을 넣는다. 필드를 추가하는 것은 버전을 올리지 않고, 의미를 바꾸거나 필드를 지울 때 올린다.
- 헬퍼는 학생 객체의 값을 계산하지 않는다(텐서 원소 읽기, GPU 동기화, `__repr__`가 무거운 객체 전체 출력 금지). 메타데이터만 읽는다.

### 4.2 헬퍼 버전 확인 — `info()`

```json
{"version": 1, "lms_kernel": "0.3.0", "contract": "0.6"}
```

- 프론트는 커널에 붙은 직후 한 번 부른다. `contract`가 프론트가 아는 계약 버전보다 **낮으면** 런타임 업데이트(설치 명령 재실행)를 안내한다(실행은 막지 않는다). 런타임이 더 높으면 안내하지 않는다(v0.12부터, 버전은 점으로 나눈 숫자로 비교).

### 4.3 환경 점검 (2.10) — `env(requirements)`

인자는 `course.yaml`의 `requirements` 배열(예: `["torch>=2.2", "numpy"]`).

```json
{
  "version": 1,
  "python": "3.12.3",
  "platform": "Linux-6.6.87-microsoft-standard-WSL2-x86_64",
  "packages": [
    {"requirement": "torch>=2.2", "name": "torch", "installed": "2.5.1", "ok": true},
    {"requirement": "numpy", "name": "numpy", "installed": null, "ok": false}
  ],
  "torch": {
    "version": "2.5.1",
    "cuda": {"available": true, "version": "12.4",
             "devices": [{"name": "Tesla T4", "memory_total": 15828320256}]},
    "mps": false
  }
}
```

- `packages`: 요구사항마다 하나. 설치 버전은 배포판 메타데이터(`importlib.metadata`)로 읽고 버전 비교는 PEP 440(`packaging`)을 따른다. 요구사항 문자열을 해석할 수 없으면 `name: null`, `installed: null`, `ok: false`와 `"error": "<이유>"`를 넣는다.
- `torch`: torch가 설치돼 있지 않으면 `null`. 설치돼 있으면 import해서 채운다(몇 초 걸릴 수 있다). 설치돼 있지만 import가 실패하면 `version`, `cuda.available: false`, `mps: false`와 `"error": "<이유>"`를 넣는다. CUDA가 없으면 `cuda.available: false`, `version: null`, `devices: []`. 메모리 단위는 바이트.
- 설치 명령 안내는 프론트가 결과를 보고 만든다(헬퍼는 명령을 만들지 않는다).

### 4.4 변수 인스펙터 (2.9) — `variables()`, `module_tree(name)`

`variables()`:

```json
{
  "version": 1,
  "variables": [
    {"name": "q", "type": "torch.Tensor", "summary": "Tensor(2, 4, 8)",
     "shape": [2, 4, 8], "dtype": "torch.float32", "device": "cpu", "nbytes": 256},
    {"name": "model", "type": "torch.nn.modules.transformer.Transformer", "summary": "Transformer",
     "params": 44140544, "trainable": 44140544},
    {"name": "lr", "type": "float", "summary": "0.001"}
  ],
  "truncated": false
}
```

- 대상: IPython 사용자 네임스페이스(`user_ns`)에서 `_`로 시작하는 이름, 모듈 객체, IPython·ipykernel이 넣은 이름을 뺀 나머지. 넣은 이름은 IPython `%who`와 같은 규칙으로 판별한다: `user_ns_hidden`에 같은 이름이 있고 값이 **같은 객체**면 제외(`In`, `Out`, `exit`, `quit`, `get_ipython`, ipykernel의 `open` 등). 학생이 같은 이름에 새 값을 넣었으면 포함한다. 이름순으로 최대 200개, 넘으면 `truncated: true`.
- 공통 필드: `name`, `type`(모듈 경로를 포함한 클래스 이름), `summary`(한 줄, 최대 120자). 규칙대로 만든 값이 120자를 넘으면 120자에서 자르고 끝에 `…`를 붙인다(예: 119~120자 문자열의 repr은 따옴표 때문에 넘친다).
- `torch.Tensor`·`numpy.ndarray`: `shape`, `dtype`, `device`(ndarray는 `"cpu"`), `nbytes`. `dtype`은 각 라이브러리의 표기를 그대로 쓴다(torch `"torch.float32"`, numpy `"float32"`).
- `torch.nn.Module`: `params`(전체 파라미터 수), `trainable`(`requires_grad`인 파라미터 수).
- 그 밖의 타입은 공통 필드만. `summary`는 숫자·bool·None·120자 이하 문자열이면 `repr`, 긴 문자열·컨테이너면 `str[500]`·`list[3]`처럼 길이만, 그 밖에는 클래스 이름. `bit_length() > 400`(약 120자리)인 int는 repr 대신 `int`로 표시한다(120자에서 잘린 숫자는 의미가 없고, 아주 큰 int는 파이썬이 repr을 거부한다). 학생이 정의한 함수·클래스도 포함한다(`type: "function"` 등).

`module_tree(name)`: 이름이 가리키는 `nn.Module`의 하위 모듈 트리.

```json
{"version": 1, "name": "model", "type": "torch.nn.modules.transformer.Transformer",
 "params": 44140544, "trainable": 44140544, "children": [
   {"name": "encoder", "type": "...TransformerEncoder", "params": 18914304, "trainable": 18914304, "children": []}
 ], "truncated": false}
```

- 깊이 최대 6, 노드당 자식 최대 100개. 루트에는 `truncated`를 항상 넣고, 하위 노드에는 잘렸을 때만 `truncated: true`를 넣는다.
- 이름이 없거나 `nn.Module`이 아니면 `KeyError`/`TypeError`를 낸다(4.1의 오류 형식).

### 4.5 시각화 위젯 (2.11) — `lms_viz`

- 커널 → 프론트 전달은 `display_data`의 커스텀 MIME `application/vnd.lms.<widget>+json`이다. 번들에는 항상 `text/plain` 대체 표현을 함께 넣어 Jupyter·Colab에서도 무언가 보이게 한다.
- 실시간 갱신(학습 곡선)은 Jupyter 표준 `display_id` + `update_display_data`를 쓴다. 갱신 메시지는 **전체 데이터**를 다시 보낸다(부분 추가 없음). 프론트는 같은 `display_id`의 출력을 교체한다.
- 크기 제한은 헬퍼가 지킨다. 넘으면 heatmap은 앞쪽 256×256만 남기고(라벨과 칸을 맞추기 위해), line·scatter는 첫 점과 끝 점을 포함해 고르게 줄인 뒤 `"truncated": true`를 넣는다. 제한 안이면 이 필드는 없다.
- 공통 선택 필드: `title`, `x_title`, `y_title`.

| MIME | 필드 | 제한 |
|---|---|---|
| `application/vnd.lms.heatmap+json` | `version`, `data`(2차원 숫자 배열, 행 우선), `x_labels`, `y_labels`(선택, 문자열 배열), `color`(`"sequential"` 기본 / `"diverging"`) | 256×256 셀 |
| `application/vnd.lms.line+json` | `version`, `series`: `[{"name", "x": [숫자], "y": [숫자]}]` | 시리즈당 10,000점, 시리즈 20개 |
| `application/vnd.lms.scatter+json` | `version`, `x`, `y`(숫자 배열), `label`(선택, 점마다 문자열), `group`(선택, 점마다 문자열 — 색 구분) | 5,000점 |

- 슬라이더·드롭다운으로 코드를 다시 실행하는 상호작용(2.11 둘째 항목)은 콘텐츠 문법(`# @slider`·`# @select`, LMS CLAUDE.md 4장)과 프론트의 일이며 이 계약에 포함하지 않는다. 런타임에는 추가로 필요한 것이 없다.

### 4.6 리소스 — `resources()` (v0.10)

커널이 도는 기계(local이면 학생 PC, Colab이면 Colab VM)의 GPU·메모리·저장 공간. 프론트는 임시 커널에서 부른다(환경 점검과 같은 방식).

```json
{
  "version": 1,
  "cpu": {"count": 8, "percent": 12.5},
  "memory": {"total": 13605867520, "available": 11811160064, "used": 1794707456},
  "disk": {"path": "/content", "total": 120942624768, "used": 40265318400, "free": 80677306368},
  "gpus": [
    {"index": 0, "name": "Tesla T4", "memory_total": 16106127360, "memory_used": 2147483648,
     "utilization": 35, "temperature": 61}
  ],
  "gpu_error": null,
  "mps": false
}
```

- 단위는 바이트, 비율은 0–100. 모르는 값은 `null`.
- GPU는 `nvidia-smi --query-gpu=index,name,memory.total,memory.used,utilization.gpu,temperature.gpu --format=csv,noheader,nounits`로 읽는다(시간 제한 5초, MiB를 바이트로 바꿈). `nvidia-smi`가 없으면 `gpus: []`, `gpu_error: null`. 실행했는데 실패하면 `gpus: []`와 `gpu_error`에 이유. GPU 사용량은 기계 전체 기준이라 다른 커널이 쓰는 메모리도 포함된다.
- `torch`는 import하지 않는다(임시 커널에서 몇 초씩 걸린다). `mps`는 macOS arm64이면 `true`로 둔다(실제 사용 가능 여부는 환경 점검 4.3의 `torch.mps`).
- 메모리·CPU는 `psutil`이 있으면 쓰고, 없으면 `/proc/meminfo`·`os.cpu_count()`로 채우고 `percent`는 `null`. 저장 공간은 커널 작업 디렉터리(`os.getcwd()`)의 `shutil.disk_usage`.
- 전체가 2초 안에 끝나야 한다(`cpu.percent`는 0.1초 간격 측정 정도).

## 5. 채점 커널 (2.6)

- 프론트가 같은 런타임에 **새 커널을 만들어**(`POST /api/kernels`) 학생 코드와 테스트 코드만 실행하고, 결과를 받은 뒤 그 커널을 종료한다(`DELETE`). 과제의 `timeout`(초)을 넘으면 프론트가 커널을 종료하고 실패로 처리한다.
- 테스트 코드는 학생에게 공개되는 것을 전제로 한다.
- 실행 방식(구현됨): 테스트 파일의 `test_*` 함수를 차례로 부르는 짧은 실행 코드를 프론트가 보낸다. 결과는 `display_data`의 `application/vnd.lms.test-results+json`(`[{"name", "passed", "message"?}]`)으로 받는다. 이 코드는 표준 IPython만 쓰므로 **런타임 쪽에 필요한 것은 없다**. 이 MIME은 프론트 내부용이라 `lms_viz`처럼 `text/plain` 대체 표현을 요구하지 않는다.

## 독립 노트북 저장 서비스 (0.13, 실험용)

- 선택 기능이다. 기존 실행 서버와 Colab 프록시의 경로와 토큰은 변경하지 않는다. 학생 PC에서 `python -m lms_kernel.workspace --origin <LMS origin> --book <name>`으로 시작하고 한 번에 한 과제만 연다. GPU 할당이나 커널 생성은 하지 않는다.
- `http://127.0.0.1:8890/lms/workspace/<name>`만 허용한다. 이름은 영문·숫자로 시작하고 영문·숫자·밑줄·하이픈 최대 96자다. 디스크 경로는 `~/LMS/workspace/<name>.ipynb`다. 다른 경로와 잘못된 Origin은 404, 별도 저장 토큰이 없는 요청은 403이다. 브라우저는 토큰을 메모리에만 두고 Authorization 헤더에 token 방식으로 보낸다.
- GET은 원본과 ETag를 반환한다. 없으면 204와 ETag `"new"`를 반환한다. PUT은 If-Match에 읽은 ETag와 본문에 nbformat 4 JSON을 보내고 204와 새 ETag를 받는다. 같은 내용 재전송은 성공한다. 충돌은 409, 32 MiB 초과는 413, 잘못된 형식은 422다. 저장 성공 전 기존 파일을 .bak.ipynb로 보관한다.
- 중앙 서버에는 제출 확정 시에만 기존 노트북 제출 경로를 사용한다. 저장 서비스와 실행 환경 종료는 별개다.

## 통합 실행 (0.14, 개발 브랜치)

- `lms-runtime --workspace --origin <origin> --port <local>`은 로컬 Jupyter와 저장 서비스를 함께 시작한다. 기존 단독 실행 명령과 별도 저장 모드는 유지한다. Jupyter 기본 포트는 8888, WSL 파일럿에서는 8891이다. 통합 저장 서비스는 8890, 선택형 Colab 브리지는 8892를 사용한다. 루프백으로만 바인딩한다.
- 연결 링크의 fragment에 `storage`와 `control`을 함께 추가한다. 실행·저장·할당 제어는 서로 다른 무작위 토큰을 사용한다. 브라우저는 링크에서 fragment를 지우고 통합 연결을 기존 실행 정보와 함께 localStorage에 보관한다. 연결 삭제 시 같이 지운다. 이전 저장 전용 링크의 수동 토큰은 메모리에만 둔다.
- 통합 모드에서는 0.13의 파일 경로 중 `lab-`으로 시작하고 `-<24자리 소문자 16진수>`로 끝나는 과제 파일을 허용한다. 파일 목록과 임의 경로는 노출하지 않는다. 저장 권한은 해당 PC의 LMS 작업 파일에 적용되며 OS 사용자나 LMS 계정 간 보안 경계를 제공하지 않는다.
- 8890에서 제어 토큰을 요구하는 `GET /lms/compute`는 상태와 세션 정보를 반환한다. `POST /lms/compute/start`만 전용 세션 이름으로 T4 할당을 요청하고, 중복 요청은 409로 거절한다. `POST /lms/compute/stop`은 이 프로세스가 만든 세션만 반납한다. 상태는 idle, starting, ready, stopping, unconfirmed다. ready일 때만 브리지 토큰을 내려준다. CLI 인증은 터미널에서 진행한다.
- GPU는 30분 유휴 시 반납한다. 브라우저 종료나 실행 환경 변경은 반납 요청이 아니다. 종료 시 반납을 시도하고 확인되지 않으면 CLI로 확인하도록 세션 이름을 표시한다. 교안은 기존 로컬 연결을 유지한다. 작업 공간은 탭에 마지막 모드만 기억하고 새로고침으로 VM을 새로 할당하지 않는다.

## 과제 파일 (0.15, 개발 브랜치)

- 기존 `<name>.ipynb`와 백업은 이동하지 않는다. 과제 데이터는 노트북 옆 `~/LMS/workspace/<name>/`에 둔다. Colab은 `/content/LMS/<name>/`을 사용한다. 통합 모드에서 코드 실행 전 `workspace_dir(name, remote)`로 커널별 초기 작업 폴더를 설정한다. 같은 커널에서 학생이 이후 변경한 작업 경로는 유지한다.
- 로컬은 저장 토큰으로 8890의 `POST /lms/files/<name>`을 사용한다. Colab은 연결된 과제 커널의 `workspace_files(name, body)`를 사용한다. body는 JSON 문자열이다. 경로는 과제 폴더 기준 디렉터리 이름 배열 dir과 한 항목의 name으로만 전달한다.
- op는 list, mkdir, upload, read, rename, delete다. 읽기와 쓰기의 data는 base64로 인코딩하며 원본 파일당 16 MiB 이하로 제한한다. rename은 새 이름 target을 받는다. 목록은 최대 2,000개이며 숨김 항목과 링크는 제외한다. 빈 폴더만 삭제할 수 있다. 업로드와 일반 이름 변경은 기존 이름과 충돌하면 거부한다.
- 탐색기에서 직접 선택한 파일만 브라우저를 거쳐 상대 환경의 과제 폴더 최상위에 복사한다. 제출물에 첨부되지 않는다. 폴더 제한은 탐색기에만 적용되며 실행한 Python 코드가 접근할 수 있는 경로를 제한하지 않는다.

## 변경 기록

- 0.15 (2026-12-24) 과제별 커널 작업 폴더 및 파일 탐색기 연동 추가.

- 0.14 (2026-12-24) 통합 실행, 복합 연결 링크, 명시적 Colab 할당과 반납 추가.

- 0.13 (2026-12-24) 과제 하나에 한정된 독립 로컬 노트북 저장 프로토콜 추가.

- 0.12 (2026-11-06): 연결 링크(2.4, `/runtime/connect#url=…&token=…`, loopback만 허용), 토큰 없는 실행 여부 확인(2장), 계약 버전 안내는 런타임이 낮을 때만(4.2). LMS_tutorial bd02413의 제안·실측에 따름. 프론트는 구현됨, 런타임 쪽 링크 출력은 LMS_tutorial이 구현.
- 0.11 (2026-11-06): 위젯 의존성(4장) — local 런타임은 `ipywidgets>=8` 설치, Colab은 이미지 버전(7.7.1)을 따름. 근거(LMS_tutorial 실측): 로컬 venv에 ipywidgets가 없어 tqdm 경고, Colab CPU 런타임은 ipywidgets 7.7.1·ipykernel 6.17.1. 프론트 동작 변경 없음.
- 0.10 (2026-11-05): 런타임 정보 `GET /lms/runtime`(2.2), Colab 사용량 `GET /lms/colab/usage`(2.3), 리소스 헬퍼 `resources()`(4.6), `runtime_kind`에 `colab` 추가(3장). 사용자 요청: 로컬·Colab 리소스 확인, Colab 크레딧·시간당 사용량, 켜진 세션 수. 프론트는 구현됨(0.10 이전 런타임에서는 해당 항목을 "업데이트 필요"로 표시). 2.3의 `raw: null`, `name: null`, `checked_at` 선택, 시간 제한, CLI 출력 참고는 LMS_tutorial 구현·실측(2026-11-06)에 맞춰 같은 버전 안에서 정했다(push 전).
- 0.9 (2026-11-05): WebSocket 메시지의 `header.session`과 URL `session_id` 일치 규칙(2장), Colab 헬퍼 복사 방식(4장). 근거(LMS_tutorial 32c2e39 실측): 두 값이 같으면 5/5 유지, 다르면 2/2 끊김. 프론트 동작 변경 없음.
- 0.1 (2026-11-03): 저장소 분리와 함께 최초 작성.
- 0.2 (2026-11-03): WebSocket 서브프로토콜 미선택 허용과 `session_id` 전달(2장), Colab 브리지 오류 형식과 종료 감지 지연(3장).
- 0.8 (2026-11-05): 유휴 종료(2.1) 개정 — local 기본 끔, Colab은 기본 60분 idle이면 `colab stop`으로 VM 반납, 학생 설정은 실행 명령 생성으로. 근거(LMS_tutorial 실측, T4, Colab CLI 0.7.5): 커널을 모두 DELETE한 뒤 6분 동안 사용률 1.15/hr 유지·잔액 감소, `colab stop` 직후 0.00/hr. Colab VM의 jupyter-server는 `cull_idle_timeout=0`.
- 0.7 (2026-11-04): 유휴 커널 종료 절(2.1) 추가(구현은 LMS_tutorial, 기본값 제안), 중앙 서버 세션 키를 `(kernel_id, runtime_kind)`로 확정(1·3장), 채점 커널 실행·결과 형식 확정(5장, 런타임 쪽 추가 작업 없음).
- 0.6 (2026-11-03): 인스펙터 `summary`의 큰 int 기준(`bit_length() > 400`)과 120자 초과 시 자르기 규칙을 구현(LMS_tutorial 37d5790)에 맞춤.
- 0.5 (2026-11-03): LMS_tutorial 구현(d202e0c)에서 정한 세부 사항 반영 — `env`의 해석 불가 요구사항(`name: null`)과 torch import 실패(`torch.error`), 인스펙터 `dtype` 표기·`summary` 규칙·함수 포함, `module_tree` 루트 `truncated`, `lms_viz` 축소 방식.
- 0.4 (2026-11-03): 인스펙터 제외 규칙을 `user_ns_hidden` 기준으로 변경(ipykernel이 넣는 `open`이 변수로 잡히던 문제). 4.1 호출 방식은 실제 ipykernel로 검증함.
- 0.3 (2026-11-03): 커널 안 헬퍼 확정(4장) — `user_expressions` 호출 방식, `info`·`env`·`variables`·`module_tree` 결과 스키마, `lms_viz` 위젯 3종(heatmap·line·scatter)의 MIME과 스키마, 실시간 갱신은 `update_display_data`.
