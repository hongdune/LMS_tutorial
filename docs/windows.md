# Windows에서 Ubuntu 처음 열기

Windows에서는 WSL로 Ubuntu를 실행합니다. 이미 Ubuntu에서 사용자 계정을 만들었다면 아래의 Python 준비 단계부터 확인하세요.

## PowerShell에서 WSL 설치하기

시작 메뉴에서 PowerShell을 찾아 **관리자 권한으로 실행**을 선택합니다.

```powershell
wsl --install
```

화면 안내에 따라 컴퓨터를 다시 시작합니다.

## Ubuntu에서 계정 만들기

시작 메뉴에서 **Ubuntu**를 엽니다. 처음 실행하면 사용할 이름과 비밀번호를 묻습니다. 이때 Ubuntu에서 쓸 계정을 만들어 주세요. 비밀번호를 입력해도 화면에는 글자나 별표가 표시되지 않습니다.

앞으로 실습 명령은 이 Ubuntu 창에서 실행합니다. 현재 계정은 다음 명령으로 확인할 수 있습니다.

```bash
whoami
```

`root`가 나오면 실습 코드도 관리자 권한으로 실행됩니다. 수업을 시작하기 전에 조교와 함께 일반 사용자 계정으로 전환하세요.

## Python 준비하기

Ubuntu에서 다음 명령을 실행합니다. 비밀번호를 물으면 앞에서 만든 Ubuntu 비밀번호를 입력합니다.

```bash
sudo apt update && sudo apt install -y python3-venv
```

이제 [LMS](https://lms.132-145-125-71.sslip.io/)의 **런타임 설치** 단계로 돌아가세요. 런타임 설치 명령은 일반 사용자로 실행합니다. 설치가 끝나면 Ubuntu를 새로 열고 실행 명령을 붙여넣으세요.
