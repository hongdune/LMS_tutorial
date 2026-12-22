# 런타임 구조

학생의 브라우저가 LMS와 실행 환경에 각각 연결한다. LMS 서버는 계정과 학습 진도, 커널 식별자를 관리한다. 코드 실행 요청과 출력은 브라우저와 학생 PC 사이에서 오간다. 한 학생이 자신의 런타임을 사용하는 구성을 전제로 한다.

```text
LMS  ───  브라우저  ───  127.0.0.1:8888
                         ├─ 로컬    Jupyter Server → ipykernel
                         └─ Colab   브리지 → Colab 프록시 → 원격 커널
```

## 설치와 연결

`install.sh`는 `~/.lms-runtime/venv`에 패키지를 설치하고 `~/.local/bin`에 실행 파일 링크를 만든다. 필요하면 셸 설정에 PATH를 추가한다. `--colab`을 지정하면 별도 환경인 `~/.colab-cli`에 CLI를 설치한다.

설치 시 `--origin`은 마지막에 보여 줄 실행 명령에 쓰인다. 주소를 저장하지 않으므로 다음 실행에도 LMS가 생성한 명령이 필요하다.

`launch.py`는 실행할 때마다 토큰을 만들고, `--origin`을 명시하면 URL과 토큰이 포함된 연결 링크를 출력한다. 로컬 서버와 브리지는 모두 루프백에만 바인딩한다. 포트를 사용할 수 없으면 다른 포트로 옮기지 않고 종료한다.

## 코드 실행

브라우저는 Jupyter REST API로 커널을 관리하고 WebSocket으로 실행 요청과 출력을 주고받는다. 커널 안에서 `frontend.py`가 변수와 환경 정보를 조회하고 `lms_viz`가 시각화 출력을 제공한다. 두 모드의 API와 메시지 형식은 [연동 규격](runtime-contract.md)에 정의한다.

로컬에서는 `server.py`가 Jupyter Server에 런타임 정보 조회 기능을 추가한다. 기본적으로 유휴 커널을 유지하며 `--idle-timeout`을 분 단위로 지정하면 실행 중인 작업을 제외하고 유휴 커널을 종료한다.

## Colab 연결

Google 로그인과 VM 할당은 Colab CLI가 담당한다. 브라우저에서 Colab 프록시로 직접 연결할 때 Origin 제약이 있어 `bridge.py`가 학생 PC에서 요청을 중계한다. 브리지는 LMS 토큰과 Origin을 확인하고 `colab_session.py`를 통해 원격 세션 정보를 읽는다. Colab 인증 정보는 브라우저에 전달하지 않는다.

- 시작할 때 커널 헬퍼를 원격 환경에 복사한다.
- 존재하지 않는 커널에 WebSocket 연결을 시도한 뒤 원격 컨테이너가 재시작된 사례가 있다. 0.6.1부터는 연결 전에 REST로 커널 존재 여부를 확인한다.
- 사용량 조회 시 `colab_usage.py`가 CLI를 호출하고 성공한 결과를 30초간 캐시한다.
- 모든 커널이 기본 60분 동안 쉬면 VM을 반납한다. `--idle-timeout 0`은 자동 반납을 끈다. 브리지 프로세스만 종료하면 VM이 남을 수 있다.

## 회귀 확인 항목

- 브라우저에서 로컬과 Colab의 런타임 정보, 리소스 표시, Colab 사용량 조회를 확인한다.
- GPT와 BERT 실습에서 모델 다운로드 진행 막대와 장시간 실행 중 WebSocket 연결을 확인한다.
- Python 3.10 CI에서 `test_idle_stop_waits_for_busy_kernel_and_open_websocket_does_not_count`가 커널 응답을 기다리다 시간 초과된 사례가 있다. 재발하면 테스트용 서버 로그와 커널 상태를 함께 확인한다.

[Colab CLI 0.7.5 실측 기록](https://github.com/hongdune/LMS_tutorial/blob/72a833b1b394662ae693117f60f2756e5bf2b914/CLAUDE.md#L71-L124)에 연결 끊김, 컨테이너 재시작, 유휴 종료의 재현 조건이 남아 있다.
