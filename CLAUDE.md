# scan — Canon G3010 시리즈 맥 스캐너

Canon G3010 시리즈 복합기(G3915에서 확인)를 맥에서 와이파이로 스캔하는 작은 웹 서버.
Canon이 맥 스캔 드라이버를 주지 않고 AirScan도 없어서, 프린터의 WSD 스캔 서비스를 SOAP로 직접 호출한다.
Python 3 표준 라이브러리만 쓴다 (외부 패키지 없음). 사용법은 README.md.

## 파일 구성

- `scan.py` — 전부 한 파일: 프린터 찾기(WS-Discovery), WSD 스캔(`CreateScanJob` → `RetrieveImage`),
  PDF 변환(`sips`), HTTP 서버(포트 7226), HTML 페이지(`PAGE` 문자열)
- `test_scan.py` — 프린터 없이 돌리는 점검. `scan.scan`, `scan.to_pdf`를 가짜로 바꿔 HTTP 동작만 본다
- `README.md` — 사용자용 설명서 (한국어)

## 반복 작업

### 실행
```bash
python3 scan.py               # 프린터 자동 탐색
python3 scan.py 192.168.0.10  # 주소 직접 지정
```
브라우저에서 `http://localhost:7226`. 터미널에서 실행했을 때만 브라우저가 자동으로 열린다 (`isatty`).

### 변경 후 점검
```bash
python3 test_scan.py   # 마지막에 "ok"가 찍혀야 함
```
이 점검은 실제 프린터 통신을 다루지 않는다. `scan()`·`call()`·`find_printer()`를 바꿨다면
실제 프린터로 한 장 스캔해서 확인한다.

### 커밋·배포 전
- 사용법·기능이 바뀌었으면 README.md 갱신
- 커밋·푸시 후 옵시디언 일지 갱신: `bash "/Volumes/기타/Obsidian/MJ/프로젝트/_generate.sh"`,
  스펙 문서 `프로젝트/scan 스펙.md`도 갱신

## 데이터 소스·외부 의존

- 프린터 WSD 엔드포인트: `http://<프린터IP>/wsd/scanservice.cgi`
- 탐색: UDP 멀티캐스트 `239.255.255.250:3702`, `wscn:ScanDeviceType` 탐색 요청
- macOS 명령: `sips` (JPEG→PDF), `scutil --get LocalHostName` (공유 주소 표시). 맥 전용.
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
- **"로컬 네트워크" 권한**: macOS가 Python의 로컬 네트워크 접근을 막으면 프린터 응답 오류가 난다.
  시스템 설정 > 개인정보 보호 및 보안 > 로컬 네트워크에서 허용.
- **스캔은 메모리에만** 최근 5개 보관. 재시작하면 사라진다.
- 포트가 이미 쓰이면 새로 띄우지 않고 기존 페이지를 브라우저로 연 뒤 종료한다.
