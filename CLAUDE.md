# scan — Canon G3010 시리즈 네트워크 스캐너

Canon G3010 시리즈 복합기(G3915에서 확인)를 와이파이로 스캔하는 작은 웹 서버.
주 사용 형태: 항상 켜진 윈도우 PC에서 `pyw scan.py <프린터IP>`로 상시 실행하고, 맥·윈도우·휴대폰은 브라우저로 접속.
맥에서 필요할 때 `python3 scan.py`로 띄워도 된다.
Canon이 맥 스캔 드라이버를 주지 않고 AirScan도 없어서, 프린터의 WSD 스캔 서비스를 SOAP로 직접 호출한다.
Python 3 표준 라이브러리만 쓴다 (외부 패키지 없음). 사용법은 README.md.

## 파일 구성

- `scan.py` — 전부 한 파일: 프린터 찾기(WS-Discovery), WSD 스캔(`CreateScanJob` → `RetrieveImage`),
  PDF 변환(JPEG를 그대로 감싸는 PDF를 직접 작성), HTTP 서버(포트 7226), HTML 페이지(`PAGE` 문자열)
- `test_scan.py` — 프린터 없이 돌리는 점검. `scan.scan`만 작은 실제 JPEG를 돌려주게 바꾸고,
  HTTP 동작과 PDF 만들기를 확인한다
- `scan.bat` — 윈도우에서 더블클릭으로 콘솔 창에 띄우는 실행 파일. `py`가 없으면 `python`을 쓰고,
  오류로 끝나면 `pause`로 메시지를 남긴다. `.gitattributes`로 CRLF 줄바꿈을 유지한다 (LF면 cmd가 오동작할 수 있음)
- `README.md` — 사용자용 설명서 (한국어)

## 반복 작업

### 실행
```bash
python3 scan.py               # 프린터 자동 탐색
python3 scan.py 192.168.0.10  # 주소 직접 지정
```
브라우저에서 `http://localhost:7226`. 터미널에서 실행했을 때만 브라우저가 자동으로 열린다 (`isatty`).
윈도우 상시 실행: 시작 프로그램 폴더(`shell:startup`)에 `pyw "C:\scan\scan.py" <프린터IP>` 바로 가기 (README 참고).

### 변경 후 점검
```bash
python3 test_scan.py   # 마지막에 "ok"가 찍혀야 함
```
이 점검은 실제 프린터 통신을 다루지 않는다. `scan()`·`call()`·`find_printer()`를 바꿨다면
실제 프린터로 한 장 스캔해서 확인한다.

### 커밋·배포 전
- 사용법·기능이 바뀌었으면 README.md 갱신
- 커밋·푸시 후 옵시디언 일지 갱신 (GitHub에서 커밋을 읽으므로 푸시가 먼저):
  - 맥: `bash "/Volumes/기타/Obsidian/MJ/프로젝트/_generate.sh"`
  - 윈도우: 볼트는 `\\mjj\기타\Obsidian\MJ`. `pwsh "\\mjj\기타\Obsidian\MJ\프로젝트\_generate.ps1"`
    (`gh` 로그인과 PowerShell 7 필요. 기본 PowerShell 5.1은 `utf8NoBOM`을 몰라 실패)
- 스펙 문서 `프로젝트/scan 스펙.md`도 갱신 (윈도우: `\\mjj\기타\Obsidian\MJ\프로젝트\scan 스펙.md`)

## 데이터 소스·외부 의존

- 프린터 WSD 엔드포인트: `http://<프린터IP>/wsd/scanservice.cgi`
- 탐색: UDP 멀티캐스트 `239.255.255.250:3702`, `wscn:ScanDeviceType` 탐색 요청
- 외부 명령: 맥에서만 `scutil --get LocalHostName` (공유 주소 표시). 윈도우는 `socket.gethostname()`.
- 저장소: https://github.com/stepersjmj-hash/scan

## 관례

- 사용자에게 보이는 글(페이지, 오류 메시지, print)은 한국어. 코드 주석·독스트링은 영어.
- 단순하게 유지: 파일 하나, 표준 라이브러리만. 일부러 단순화한 부분은 `# ponytail:` 주석으로
  한계와 바꿔야 할 조건을 적는다.
- 커밋 메시지: 한국어 한 줄 요약 (예: `스캔 해상도 선택 추가`).

## 함정과 해결책

- **해상도는 150/300/600만** 프린터가 받는다. 다른 값은 서버에서 400으로 거부한다 (`RESOLUTIONS`).
- **A4 크기**는 1/1000인치 단위 `8268 x 11680`. 유리판 전체는 8500 x 11680.
- **프린터는 스캔 작업을 한 번에 하나만** 받는다 → `scanner_busy` 잠금, 바쁘면 409.
- **이미지 추출**은 MIME을 파싱하지 않고 JPEG 시작·끝 표시(`FFD8`…`FFD9`)로 잘라낸다.
  프린터가 다른 형식을 보내면 `email.parser`로 바꿔야 한다.
- **탐색 UDP는 응답이 빠질 수 있어** 4번 보낸다. 스캐너가 여러 대면 처음 응답한 것을 쓰므로 주소를 직접 지정한다.
- **VPN(Tailscale 등)이 켜져 있으면 윈도우가 멀티캐스트를 VPN 쪽으로 보내** 탐색이 실패했다 (2026-12-10).
  그래서 탐색 요청을 `local_addresses()`의 모든 네트워크로 `IP_MULTICAST_IF`를 바꿔 가며 보낸다.
- **"로컬 네트워크" 권한**: macOS가 Python의 로컬 네트워크 접근을 막으면 프린터 응답 오류가 난다.
  시스템 설정 > 개인정보 보호 및 보안 > 로컬 네트워크에서 허용.
- **스캔 보관**: 페이지에서 받을 수 있는 것은 메모리의 최근 5개. 별도로 모든 스캔을 `SAVE_DIR`
  (`scan.py` 옆 `scans/`, `.gitignore`에 있음)에 프린터가 준 JPEG 그대로 `.jpg`로 저장한다.
  저장 실패는 로그만 남기고 스캔은 그대로 돌려준다. 점검은 `SAVE_DIR`을 임시 폴더로 바꿔서 돌린다.
- **프린터는 JPEG(`exif`)만 보낸다** (`GetScannerElements`로 확인, 압축 품질 50 고정, `RGB24`만).
  PNG 등 다른 형식은 서버에서 JPEG를 풀어야 하는데 표준 라이브러리에 JPEG 디코더가 없고,
  화질은 그대로인 채 파일만 6배 넘게 커져서 하지 않는다 (2026-12-10 사용자 결정: 자동 저장은 JPG).
- 포트가 이미 쓰이면 새로 띄우지 않고 기존 페이지를 브라우저로 연 뒤 종료한다.
  윈도우에서는 `SO_REUSEADDR`이 두 번째 실행을 같은 포트에 조용히 붙여 버리므로 `Server.allow_reuse_address`를 끈다.
- **`pythonw`(`pyw`)로 실행하면 `sys.stdout`/`sys.stderr`가 `None`**이라 print와 요청 로그가 죽는다.
  시작할 때 둘을 `scan.log`로 돌린다 (시작마다 덮어씀, `.gitignore`에 있음).
- **윈도우 방화벽 규칙은 실행 파일별**이다. `python.exe`로 허용해도 `pythonw.exe`는 따로 허용해야 한다.
- **PDF 쪽 크기**는 JPEG 픽셀 수 × 72 / 스캔 dpi. dpi는 스캔할 때 `scans`에 함께 저장한다.
- 윈도우 실기기: `scan.bat`으로 실행해 프린터 자동 탐색까지 확인했다 (2026-12-09).
  실제 스캔(300dpi, `scan()` 직접 호출)도 확인했다 (2026-12-10). 방화벽(다른 기기 접속)·`pyw` 자동 실행은 아직 확인하지 않았다.
