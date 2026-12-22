# 개발 환경과 테스트

Python 3.10 이상에서 저장소 루트를 기준으로 실행합니다. WSL에서는 Ubuntu 홈 디렉터리 아래에 저장소를 두세요.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q -ra
```

테스트에는 실제 ipykernel을 사용하는 통합 테스트가 포함됩니다. Colab 브리지는 로컬 Jupyter Server와 테스트용 CLI로 검증하므로 Google 계정이 필요 없습니다.

NumPy와 PyTorch가 필요한 테스트는 해당 패키지가 없으면 건너뜁니다. Linux에서 CI와 같은 CPU 환경을 구성하려면 아래 명령을 실행합니다.

```bash
.venv/bin/pip install numpy torch --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple
.venv/bin/pytest -q -ra
```

## 로컬 LMS와 연결하기

```bash
.venv/bin/lms-runtime --origin http://localhost:3000
```

다른 환경에서는 브라우저에서 LMS를 연 주소의 스킴, 호스트, 포트만 지정합니다. 강의 경로와 끝의 슬래시는 제외합니다. 연결 링크나 토큰은 테스트 로그와 이슈에 남기지 않습니다.

## 변경 전 확인할 사항

- [런타임 구조](docs/architecture.md)에서 변경할 모듈과 테스트 범위를 확인합니다.
- [연동 규격](docs/runtime-contract.md)의 원본은 LMS 저장소에 있습니다. 인터페이스가 바뀌면 규격 버전과 변경 기록을 갱신하고 두 저장소의 문서를 동일하게 유지합니다.
- 학생에게 표시되는 안내는 한국어로, 코드 식별자와 커밋 메시지는 영어로 작성합니다.
- 학생용 설치 명령은 LMS에서 관리합니다. 설치 옵션을 바꿀 때는 LMS가 생성하는 명령도 확인합니다.
