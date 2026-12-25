# TASK-003 Git 제출 버튼 클릭 재검증

2026-12-25 · LMS `ff459cb` · LMS_tutorial `77d98c1` · WSL2 · Chromium 158 헤드리스 · Playwright 1.66.1

## 결론

TASK-002의 페이지 전체 선택자를 재구성해 시간 초과를 두 설정에서 재현했다. 정확한 이름이 ‘제출’인 버튼은 페이지에 두 개였다. 첫 번째는 답을 고르기 전 비활성 상태인 퀴즈 버튼이었다. Git 폼 안의 제출 버튼은 하나였고 활성 상태였다. 일반 클릭 4회가 모두 성공했고 중복 제출은 없었다. 이 조건에서는 자동화 선택자가 원인이며 앱 수정은 필요하지 않다.

## 재현 방법

임시 사본·HOME·SQLite에서 공개 교안에 미응답 객관식 퀴즈, 노트북 과제, Git 전용 과제를 순서대로 배치했다. 아래에 스크롤을 위한 본문을 추가했다. 학생으로 로그인하고 웹 13300, API 18300에서 먼저 `LMS_WORKSPACE_ENABLED=0`, 이후 변수를 해제하고 프론트엔드를 재시작해 기본 설정을 확인했다. GPU와 Jupyter는 사용하지 않았다.

다음 선택자를 사용했다. 각 시도에서 입력 직후 일반 클릭만 수행했다. 매번 실제 요청, DB 건수와 새로고침 후 Git 과제 이력을 확인한 뒤 다음 시도를 진행했다.

```python
git = page.locator('input[placeholder^="https://github.com/"]')
form = page.locator("form").filter(has=git)
button = form.get_by_role("button", name="제출", exact=True)
assert form.count() == button.count() == 1
git.fill(test_url)
button.click(timeout=8000)
```

## Git 폼 내부 클릭

화면은 1700×980이다. 클릭 시간은 click 호출부터 반환까지, 이후 대기는 반환부터 해당 Git 제출 Server Action 응답 본문 수신 완료까지 측정했다. 두 값은 밀리초 단위다. 좌표는 입력 전 뷰포트 기준 CSS 픽셀로 반올림했다.

| 설정 | 스크롤 Y | 버튼 중심 | 클릭 | 이후 대기 | 새로고침 후 Git 이력 |
|---|---:|---|---:|---:|---|
| 0 | 0 | (1123, 932) | 225 | 275 | 0 → 1 |
| 0 | 510 | (1123, 422) | 68 | 216 | 1 → 2 |
| 기본 | 0 | (1123, 980) | 84 | 79 | 2 → 3 |
| 기본 | 510 | (1123, 470) | 78 | 47 | 3 → 4 |

각 클릭에 제출 요청 1건, HTTP 200, 성공 문구, SQLite Git 행 1건 증가를 확인했다. API의 Git 제출 성공도 총 4건이다. 콘솔 및 페이지 오류는 없었다.

## 가림 여부와 기존 선택자

- 스크롤 0에서 맨 위로 버튼은 없었다. 설정 0에서 중심의 `document.elementFromPoint`는 Git 버튼이었다. 기본 설정에서는 중심 Y가 980.47로 화면 밖이라 null이었다. 별도 무제출 확인에서 14px 스크롤 후 중심과 1700×1080 화면의 스크롤 0 중심 모두 Git 버튼이었다.
- 스크롤 510에서 두 설정 모두 맨 위로 버튼의 좌상단은 (1114, 924), 크기는 40×40이었다. Git 버튼 중심은 두 경우 모두 Git 버튼 자체였고 가림이 없었다.
- TASK-002 임시 스크립트는 정리된 상태여서 당시 사용한 `page.get_by_role("button", name="제출", exact=True).first`를 재구성했다. 스크롤 0에서 두 설정 모두 전체 2개 중 첫 번째 퀴즈 버튼의 중심은 (530, 552)였다. 중심에 가림은 없었고 disabled가 true였다. Git 입력 후 이 선택자로 일반 클릭을 시도하면 설정 0에서 8015ms, 기본에서 8028ms 후 시간 초과가 발생했다.
- 클릭 로그는 `waiting for element to be visible, enabled and stable` → `element is not enabled` → `retrying click action`을 반복했다. 두 시도 모두 제출 요청 0건, DB 증가 0건, 콘솔 오류 0건이었다. 향후 자동화는 Git 입력 폼 안에서 버튼 한 개를 확인한 뒤 클릭한다.
