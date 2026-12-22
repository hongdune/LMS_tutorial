# LMS Runtime

[딥러닝 실습 사이트](https://lms.132-145-125-71.sslip.io/)에서 작성한 Python 코드를 내 컴퓨터나 Google Colab에서 실행하는 프로그램입니다.

처음 실습한다면 **LMS의 런타임 설정**을 열어 주세요. 운영체제와 실행 환경을 선택하면 설치부터 연결까지 필요한 명령이 순서대로 나옵니다. 이 저장소를 내려받을 필요는 없습니다.

## 다음 수업에서 다시 연결하기

1. 터미널을 엽니다. Windows에서는 시작 메뉴에서 Ubuntu를 엽니다.
2. Colab을 사용한다면 먼저 [GPU 런타임을 할당](docs/colab.md#실습을-시작할-때)받습니다.
3. LMS에서 **실행 명령**을 복사해 터미널에 붙여넣습니다. 설치는 처음 한 번이면 됩니다.
4. 터미널에 나온 **연결 링크**를 엽니다. 프로그램을 다시 실행할 때마다 새 링크가 만들어집니다.

실습하는 동안 터미널을 열어 두세요. 로컬에서 실행한 코드는 내 계정으로 파일을 읽거나 수정할 수 있습니다. **연결 링크와 Token은 다른 사람에게 보내지 마세요.**

실습이 끝나면 터미널에서 5초 안에 `Ctrl+C`를 두 번 누릅니다. Colab을 썼다면 [런타임 반납](docs/colab.md#실습을-마칠-때)까지 해 주세요.

## 도움이 필요할 때

- [Windows에서 Ubuntu 처음 열기](docs/windows.md)
- [Colab에서 GPU 사용하기](docs/colab.md)
- [설치 오류와 연결 문제 해결하기](docs/troubleshooting.md)

## 개발 문서

이 저장소에는 학생 컴퓨터에서 실행하는 `lms-runtime`과 실습용 Python 패키지가 있습니다. 강의 화면과 콘텐츠는 [LMS 저장소](https://github.com/hongdune/LMS)에서 관리합니다.

[개발 환경과 테스트](CONTRIBUTING.md) · [런타임 구조](docs/architecture.md) · [LMS 연동 규격](docs/runtime-contract.md)
