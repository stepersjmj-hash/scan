#!/usr/bin/env python3
"""Scan page for a Canon G3010 series printer (tested on a G3915) on Wi-Fi.

Canon ships no Mac scan driver for this model and the printer has no AirScan,
so this talks to the printer's WSD scan service directly and serves a small web
page for it. Runs on Windows or macOS with the standard library only.

Run:   python3 scan.py                 (finds the printer on the network)
       python3 scan.py 192.168.0.10    (or name the printer's address)
       pyw scan.py 192.168.0.10        (Windows, no console; output goes to scan.log)
Open:  http://localhost:7226 on this computer, or the address shown at the
       bottom of the page from any other device on the same network.
"""
import errno
import json
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PRINTER_IP = ""  # set at startup: the command-line argument, else found on the network
PORT = 7226
SCAN = "http://schemas.microsoft.com/windows/2006/08/wdp/scan"
WIDTH, HEIGHT = 8268, 11680  # A4 in 1/1000 inch; the glass is 8500 x 11680
RESOLUTIONS = ("150", "300", "600")  # the only values the printer accepts
SAVE_DIR = Path(__file__).with_name("scans")  # every scan is also kept here as a JPG

# ponytail: the last 5 scans live in memory only; write them to disk if they must survive a restart.
scans = {}  # scan id -> (file name without extension, JPEG bytes, dpi)
scanner_busy = threading.Lock()  # the printer runs one scan job at a time


def local_addresses():
    """This computer's IPv4 addresses, one per network it is on (Wi-Fi, Ethernet, VPN)."""
    try:
        found = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    return sorted({info[4][0] for info in found if not info[4][0].startswith("127.")})


def find_printer():
    """Ask the local network (WS-Discovery) for a WSD scanner and return its address."""
    # ponytail: takes the first WSD scanner that answers; with several on one
    # network, name the printer's address on the command line instead.
    # The probe goes out on every network: with a VPN such as Tailscale on, Windows
    # sends multicast to the VPN by default and the printer never hears it.
    interfaces = ["0.0.0.0"] + local_addresses()  # 0.0.0.0 = the system's default choice
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.settimeout(1)
        for _ in range(4):  # UDP can drop, and the printer skips some probes
            probe = (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope"'
                ' xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing"'
                ' xmlns:wsd="http://schemas.xmlsoap.org/ws/2005/04/discovery"'
                f' xmlns:wscn="{SCAN}"><soap:Header>'
                "<wsa:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</wsa:To>"
                "<wsa:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</wsa:Action>"
                f"<wsa:MessageID>urn:uuid:{uuid.uuid4()}</wsa:MessageID></soap:Header><soap:Body>"
                "<wsd:Probe><wsd:Types>wscn:ScanDeviceType</wsd:Types></wsd:Probe>"
                "</soap:Body></soap:Envelope>"
            )
            sent = False
            for interface in interfaces:
                try:
                    udp.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(interface))
                    udp.sendto(probe.encode(), ("239.255.255.250", 3702))
                    sent = True
                except OSError:  # this network cannot send multicast
                    pass
            if not sent:  # no network at all
                break
            try:
                while True:
                    data, (address, _) = udp.recvfrom(8192)
                    if b"ScanDeviceType" in data:
                        return address
            except OSError:  # the timeout, or an error from one network: probe again
                pass
    return ""


def call(action, body):
    url = f"http://{PRINTER_IP}/wsd/scanservice.cgi"
    envelope = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope"'
        ' xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing"'
        f' xmlns:sca="{SCAN}"><soap:Header>'
        f"<wsa:To>{url}</wsa:To><wsa:Action>{SCAN}/{action}</wsa:Action>"
        f"<wsa:MessageID>urn:uuid:{uuid.uuid4()}</wsa:MessageID>"
        "<wsa:ReplyTo><wsa:Address>http://schemas.xmlsoap.org/ws/2004/08/addressing/role/anonymous"
        f"</wsa:Address></wsa:ReplyTo></soap:Header><soap:Body>{body}</soap:Body></soap:Envelope>"
    )
    request = urllib.request.Request(
        url, envelope.encode(), {"Content-Type": "application/soap+xml; charset=utf-8"}
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            return response.read()
    except OSError as error:  # includes HTTP errors and timeouts
        raise RuntimeError(f"프린터({PRINTER_IP}) 응답 오류: {error}")


def scan(dpi):
    """Scan one A4 page from the glass and return it as JPEG bytes."""
    reply = call(
        "CreateScanJob",
        "<sca:CreateScanJobRequest><sca:ScanTicket>"
        "<sca:JobDescription><sca:JobName>scan</sca:JobName>"
        "<sca:JobOriginatingUserName>mac</sca:JobOriginatingUserName>"
        "<sca:JobInformation>scan.py</sca:JobInformation></sca:JobDescription>"
        "<sca:DocumentParameters><sca:Format>exif</sca:Format>"
        "<sca:ImagesToTransfer>1</sca:ImagesToTransfer><sca:InputSource>Platen</sca:InputSource>"
        "<sca:ContentType>Photo</sca:ContentType>"
        f"<sca:InputSize><sca:InputMediaSize><sca:Width>{WIDTH}</sca:Width>"
        f"<sca:Height>{HEIGHT}</sca:Height></sca:InputMediaSize></sca:InputSize>"
        "<sca:MediaSides><sca:MediaFront><sca:ScanRegion>"
        "<sca:ScanRegionXOffset>0</sca:ScanRegionXOffset><sca:ScanRegionYOffset>0</sca:ScanRegionYOffset>"
        f"<sca:ScanRegionWidth>{WIDTH}</sca:ScanRegionWidth>"
        f"<sca:ScanRegionHeight>{HEIGHT}</sca:ScanRegionHeight></sca:ScanRegion>"
        "<sca:ColorProcessing>RGB24</sca:ColorProcessing>"
        f"<sca:Resolution><sca:Width>{dpi}</sca:Width><sca:Height>{dpi}</sca:Height></sca:Resolution>"
        "</sca:MediaFront></sca:MediaSides></sca:DocumentParameters>"
        "</sca:ScanTicket></sca:CreateScanJobRequest>",
    ).decode(errors="replace")
    job_id = re.search(r"JobId>([^<]+)<", reply)
    job_token = re.search(r"JobToken>([^<]+)<", reply)
    if not job_id or not job_token:
        raise RuntimeError("프린터가 스캔을 시작하지 않음")

    data = call(
        "RetrieveImage",
        f"<sca:RetrieveImageRequest><sca:JobId>{job_id.group(1)}</sca:JobId>"
        f"<sca:JobToken>{job_token.group(1)}</sca:JobToken>"
        "<sca:DocumentDescription><sca:DocumentName>scan</sca:DocumentName></sca:DocumentDescription>"
        "</sca:RetrieveImageRequest>",
    )
    # ponytail: cuts the JPEG out by its start/end markers instead of parsing the
    # MIME multipart reply; use email.parser if the printer ever sends another format.
    start, end = data.find(b"\xff\xd8"), data.rfind(b"\xff\xd9")
    if start < 0 or end < start:
        raise RuntimeError("프린터 응답에 이미지 없음")
    return data[start : end + 2]


def jpeg_size(jpeg):
    """Return (width, height, colour components) from the JPEG's frame header."""
    i = 2  # after the start marker
    while i + 9 < len(jpeg) and jpeg[i] == 0xFF:
        marker = jpeg[i + 1]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):  # a frame header
            height = int.from_bytes(jpeg[i + 5 : i + 7], "big")
            width = int.from_bytes(jpeg[i + 7 : i + 9], "big")
            return width, height, jpeg[i + 9]
        i += 2 + int.from_bytes(jpeg[i + 2 : i + 4], "big")
    raise RuntimeError("스캔 이미지의 크기를 읽지 못함")


def to_pdf(jpeg, dpi):
    """Wrap the JPEG unchanged in a one-page PDF sized to the paper (no re-compression)."""
    width, height, components = jpeg_size(jpeg)
    colors = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}
    if components not in colors:
        raise RuntimeError("지원하지 않는 이미지 색상 형식")
    page_w, page_h = width * 72 / int(dpi), height * 72 / int(dpi)  # PDF points
    drawing = f"q {page_w:.2f} 0 0 {page_h:.2f} 0 0 cm /Im0 Do Q".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w:.2f} {page_h:.2f}]"
        " /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>".encode(),
        f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height}"
        f" /ColorSpace {colors[components]} /BitsPerComponent 8 /Filter /DCTDecode"
        f" /Length {len(jpeg)} >>\nstream\n".encode() + jpeg + b"\nendstream",
        f"<< /Length {len(drawing)} >>\nstream\n".encode() + drawing + b"\nendstream",
    ]
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    pdf += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(pdf)


def host_name():
    """This computer's name as other devices on the network can reach it."""
    if sys.platform == "darwin":  # the Bonjour name, e.g. my-mac.local
        name = subprocess.run(
            ["scutil", "--get", "LocalHostName"], capture_output=True, text=True
        ).stdout.strip()
        return name and name + ".local"
    return socket.gethostname()  # Windows: the PC name


def share_addresses():
    """Addresses other devices on the same network can open."""
    name = host_name()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect((PRINTER_IP, 80))  # sends nothing; finds the interface facing the printer
            ip = probe.getsockname()[0]
        except OSError:
            ip = ""
    return [f"http://{host}:{PORT}" for host in (name, ip) if host]


def save_copy(name, jpeg):
    """Keep the scan as the printer's JPEG on this computer; a failure here must not lose the scan itself."""
    try:
        SAVE_DIR.mkdir(exist_ok=True)
        Path(SAVE_DIR, name + ".jpg").write_bytes(jpeg)
    except OSError as error:
        print(f"스캔 파일 저장 실패 ({SAVE_DIR}): {error}", file=sys.stderr)


class Server(ThreadingHTTPServer):
    # On Windows this socket option lets a second copy share the port silently.
    allow_reuse_address = sys.platform != "win32"


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, content_type, body, download_name=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, status, **fields):
        self.reply(status, "application/json", json.dumps(fields).encode())

    def do_GET(self):
        url = urlparse(self.path)
        file = re.fullmatch(r"/file/([\w-]+)\.(jpg|pdf)", url.path)
        if url.path == "/":
            addresses = " 또는 ".join(share_addresses())
            page = PAGE.replace("{{ADDRESSES}}", addresses).replace("{{PRINTER}}", PRINTER_IP)
            self.reply(200, "text/html; charset=utf-8", page.encode())
        elif file and file.group(1) in scans:
            name, jpeg, dpi = scans[file.group(1)]
            if file.group(2) == "pdf":
                try:
                    pdf = to_pdf(jpeg, dpi)
                except RuntimeError as error:
                    return self.reply_json(500, error=str(error))
                self.reply(200, "application/pdf", pdf, name + ".pdf")
            else:
                download = name + ".jpg" if "download" in parse_qs(url.query) else None
                self.reply(200, "image/jpeg", jpeg, download)
        else:
            self.reply_json(404, error="없는 주소")

    def do_POST(self):
        url = urlparse(self.path)
        dpi = parse_qs(url.query).get("dpi", [""])[0]
        if url.path != "/scan":
            return self.reply_json(404, error="없는 주소")
        if dpi not in RESOLUTIONS:
            return self.reply_json(400, error="해상도는 150, 300, 600 중 하나")
        if not scanner_busy.acquire(blocking=False):
            return self.reply_json(409, error="다른 스캔 진행 중. 잠시 후 다시 시도")
        try:
            jpeg = scan(dpi)
        except RuntimeError as error:
            return self.reply_json(502, error=str(error))
        finally:
            scanner_busy.release()
        name = time.strftime("scan-%Y%m%d-%H%M%S")
        save_copy(name, jpeg)
        scan_id = secrets.token_urlsafe(12)  # unguessable, so others on the network cannot fetch it
        scans[scan_id] = (name, jpeg, dpi)
        while len(scans) > 5:
            del scans[next(iter(scans))]
        self.reply_json(200, id=scan_id)


PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>스캐너</title>
<style>
  :root {
    color-scheme: light dark;
    --page: #f4f5f7; --card: #ffffff; --text: #1c1d21; --muted: #666b76;
    --line: #dcdfe5; --accent: #1f6feb; --on-accent: #ffffff; --error: #c62828;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --page: #131417; --card: #1d1f24; --text: #eceef2; --muted: #9aa0ac;
      --line: #33363e; --accent: #5b9bff; --on-accent: #0b1220; --error: #ff8a80;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 24px 16px 40px; background: var(--page); color: var(--text);
    font: 16px/1.5 -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", sans-serif;
  }
  main { max-width: 560px; margin: 0 auto; }
  h1 { font-size: 26px; margin: 0; letter-spacing: -0.01em; }
  .model { color: var(--muted); margin: 2px 0 20px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 20px; }
  .card + .card { margin-top: 16px; }
  fieldset { border: 0; padding: 0; margin: 0 0 16px; }
  legend { font-weight: 600; padding: 0; margin-bottom: 8px; }
  .choices { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  .choices label {
    display: block; text-align: center; padding: 10px 4px; border: 1px solid var(--line);
    border-radius: 10px; cursor: pointer;
  }
  .choices input { position: absolute; opacity: 0; }
  .choices b { display: block; font-size: 18px; font-variant-numeric: tabular-nums; }
  .choices small { color: var(--muted); }
  .choices label:has(input:checked) { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
  .choices label:has(input:focus-visible), button:focus-visible, a:focus-visible {
    outline: 3px solid var(--accent); outline-offset: 2px;
  }
  button, .button {
    display: block; width: 100%; padding: 13px; border: 1px solid var(--accent); border-radius: 10px;
    background: var(--accent); color: var(--on-accent); font: inherit; font-weight: 600;
    text-align: center; text-decoration: none; cursor: pointer;
  }
  button:disabled { opacity: 0.6; cursor: progress; }
  .button.secondary { background: transparent; color: var(--accent); }
  #status { margin: 12px 0 0; min-height: 1.5em; color: var(--muted); }
  #status.error { color: var(--error); }
  #result img { display: block; width: 100%; border: 1px solid var(--line); border-radius: 6px; background: #fff; }
  .save { display: grid; grid-template-columns: 2fr 1fr; gap: 8px; margin-top: 14px; }
  footer { margin-top: 20px; color: var(--muted); font-size: 14px; overflow-wrap: anywhere; }
</style>
</head>
<body>
<main>
  <h1>스캐너</h1>
  <p class="model">프린터 {{PRINTER}} · A4 컬러</p>

  <form class="card">
    <fieldset>
      <legend>해상도</legend>
      <div class="choices">
        <label><input type="radio" name="dpi" value="150"><b>150</b><small>빠름</small></label>
        <label><input type="radio" name="dpi" value="300"><b>300</b><small>표준</small></label>
        <label><input type="radio" name="dpi" value="600" checked><b>600</b><small>고화질</small></label>
      </div>
    </fieldset>
    <button type="submit">스캔 시작</button>
    <p id="status" role="status">문서를 유리판에 올리고 스캔 시작을 누르세요.</p>
  </form>

  <section class="card" id="result" hidden>
    <a id="open" target="_blank"><img id="preview" alt="스캔한 문서 미리보기"></a>
    <div class="save">
      <a class="button" id="pdf">PDF 저장</a>
      <a class="button secondary" id="jpg">JPG 저장</a>
    </div>
  </section>

  <footer>같은 와이파이의 다른 기기에서 열기: {{ADDRESSES}}<br>
  스캔은 서버 컴퓨터의 scans 폴더에도 JPG로 저장됩니다.</footer>
</main>
<script>
  const form = document.querySelector('form');
  const button = form.querySelector('button');
  const status = document.getElementById('status');

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const dpi = new FormData(form).get('dpi');
    button.disabled = true;
    status.className = '';
    status.textContent = '스캔 중… 해상도가 높을수록 오래 걸립니다.';
    try {
      const response = await fetch('/scan?dpi=' + dpi, { method: 'POST' });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      const file = '/file/' + result.id;
      document.getElementById('preview').src = file + '.jpg';
      document.getElementById('open').href = file + '.jpg';
      document.getElementById('pdf').href = file + '.pdf';
      document.getElementById('jpg').href = file + '.jpg?download';
      document.getElementById('result').hidden = false;
      status.textContent = '스캔 완료 (' + dpi + ' dpi). 아래에서 저장하세요.';
    } catch (error) {
      status.className = 'error';
      status.textContent = '스캔 실패: ' + error.message;
    } finally {
      button.disabled = false;
    }
  });
</script>
</body>
</html>
"""


if __name__ == "__main__":
    if sys.stdout is None or sys.stderr is None:  # started by pythonw on Windows: no console
        # ponytail: one log per start, overwritten each time; rotate it if the PC never restarts.
        log = open(Path(__file__).with_name("scan.log"), "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    local = f"http://localhost:{PORT}"
    try:
        server = Server(("", PORT), Handler)  # "" = reachable from the whole local network
    except OSError as error:
        if error.errno not in (errno.EADDRINUSE, getattr(errno, "WSAEADDRINUSE", None)):
            raise
        webbrowser.open(local)
        sys.exit(f"이미 실행 중: {local}")
    PRINTER_IP = sys.argv[1] if len(sys.argv) > 1 else find_printer()
    if not PRINTER_IP:
        sys.exit("프린터를 찾지 못함. 프린터 주소를 직접 지정: python3 scan.py 192.168.0.10")
    print(f"프린터: {PRINTER_IP}")
    print(f"스캐너 페이지: {local}")
    print("다른 기기에서:", " 또는 ".join(share_addresses()))
    print(f"스캔 파일 보관: {SAVE_DIR}")
    print("종료: Ctrl+C")
    if sys.stdout.isatty():  # opened by a person in Terminal, not by a background launcher
        webbrowser.open(local)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
