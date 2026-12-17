"""
server.py - server laptop Kinetra (telerehabilitasi tangan pasca stroke)

Satu server melayani:
  /          halaman laptop (kontrol sesi, video tracking, metrik, umpan balik)
  /phone     halaman HP (tangan 3D + aktivitas VR, mode split untuk holder cardboard)
  /report    laporan untuk perawat/fisioterapis (grafik, ekspor CSV, cetak/PDF)

Transport data: WebSocket (/ws) dengan cadangan otomatis SSE (/events) + POST (/cmd),
jadi tetap jalan di jaringan yang menolak WebSocket.

Jalankan:
    python server.py --demo        # tanpa webcam (tangan palsu) untuk tes koneksi
    python server.py               # webcam laptop
    python server.py --https       # untuk giroskop HP (butuh HTTPS)
"""
import argparse
import asyncio
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)  # True saat dijalankan dari installer (PyInstaller)
if FROZEN and not os.environ.get("KINETRA_DATA"):
    # Program terpasang di Program Files (tidak bisa ditulisi): simpan data sesi di folder pengguna.
    os.environ["KINETRA_DATA"] = str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Kinetra" / "data")

import cv2
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket

import reporting
from evaluator import ACTIVITIES, DEFAULT_CFG
from session import SessionManager
from tracker import HandTracker

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))  # folder static/ dan config.json
CFG = {"cam": 0, "demo": False, "port": 8000, "width": 1280, "height": 720, "https": False, "open": False}
STATE = {"error": None, "ip": "127.0.0.1", "fps": 0.0}
LATEST = {"jpeg": None, "seq": 0}
CMDQ = queue.Queue()
APP_CFG = None


def load_cfg():
    """Gabungkan DEFAULT_CFG dengan config.json (ubah angka kalibrasi di config.json, bukan di kode)."""
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    cfg.setdefault("session", {"duration_scale": 1.0})
    p = BASE / "config.json"
    if p.exists():
        try:
            user = json.loads(p.read_text(encoding="utf-8"))
            for k, v in user.items():
                if isinstance(v, dict):
                    cfg.setdefault(k, {}).update(v)
                else:
                    cfg[k] = v
        except ValueError as e:
            print("!! config.json rusak, memakai nilai bawaan:", e)
    return cfg


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


# ------------------------------------------------------------------ hub klien
class Client:
    """Satu klien. Frame: hanya yang terbaru disimpan (klien lambat melewati frame). Event: selalu dikirim."""

    def __init__(self, role):
        self.role = role
        self.frame = None
        self.events = deque()
        self.wake = asyncio.Event()

    def push_frame(self, text):
        self.frame = text
        self.wake.set()

    def push_event(self, text):
        self.events.append(text)
        self.wake.set()

    def drain(self):
        out = list(self.events)
        self.events.clear()
        if self.frame is not None:
            out.append(self.frame)
            self.frame = None
        self.wake.clear()
        return out


class Hub:
    def __init__(self):
        self.clients = set()

    def add(self, role):
        c = Client(role)
        self.clients.add(c)
        return c

    def remove(self, c):
        self.clients.discard(c)

    def frame(self, text):
        for c in list(self.clients):
            c.push_frame(text)

    def event(self, text):
        for c in list(self.clients):
            c.push_event(text)

    def count(self, role):
        return sum(1 for c in self.clients if c.role == role)


hub = Hub()


# ------------------------------------------------------------- thread pekerja
def worker(loop, stop):
    tracker = HandTracker(demo=CFG["demo"], cfg=APP_CFG)
    sm = SessionManager(APP_CFG, tracker)
    cap = None
    if not CFG["demo"]:
        cap = cv2.VideoCapture(CFG["cam"])
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, CFG["width"])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CFG["height"])
        if not cap.isOpened():
            STATE["error"] = f"Webcam {CFG['cam']} tidak bisa dibuka. Coba --cam 1 atau jalankan --demo."
            print("!!", STATE["error"])
            return
    try:
        while not stop.is_set():
            frame = None
            if CFG["demo"]:
                time.sleep(1 / 30)
            else:
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue
            while True:
                try:
                    sm.command(CMDQ.get_nowait())
                except queue.Empty:
                    break
                except Exception as e:  # perintah rusak tidak boleh mematikan pekerja
                    print("!! perintah gagal:", e)

            t = time.time()
            payload, annotated = tracker.step(frame, t)
            STATE["fps"] = payload.get("fps", 0.0)
            msg = sm.process(payload, t)

            h, w = annotated.shape[:2]
            if w > 640:
                annotated = cv2.resize(annotated, (640, int(h * 640 / w)))
            ok, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                LATEST["jpeg"] = buf.tobytes()
                LATEST["seq"] += 1

            text = json.dumps(msg, separators=(",", ":"))
            ev_texts = [json.dumps(e, ensure_ascii=False) for e in sm.events]
            sm.events.clear()

            def push(text=text, ev_texts=ev_texts):
                hub.frame(text)
                for e in ev_texts:
                    hub.event(e)

            loop.call_soon_threadsafe(push)
    finally:
        sm.shutdown()
        if cap:
            cap.release()


@asynccontextmanager
async def lifespan(app):
    loop = asyncio.get_running_loop()
    stop = threading.Event()
    reporting.ensure_dirs()
    threading.Thread(target=worker, args=(loop, stop), daemon=True).start()
    STATE["ip"] = lan_ip()
    scheme = "https" if CFG["https"] else "http"
    print("\n" + "=" * 60)
    print(" Kinetra server jalan", "(mode demo)" if CFG["demo"] else "")
    print(f" Laptop  : {scheme}://localhost:{CFG['port']}/")
    print(f" HP      : {scheme}://{STATE['ip']}:{CFG['port']}/phone")
    print(f" Laporan : {scheme}://localhost:{CFG['port']}/report")
    if CFG["https"]:
        print(" HTTPS memakai sertifikat buatan sendiri: di HP pilih Lanjutkan/Advanced > Proceed.")
    print("=" * 60 + "\n")
    if CFG["open"]:
        threading.Timer(1.5, lambda: webbrowser.open(f"{scheme}://localhost:{CFG['port']}/")).start()
    yield
    stop.set()


# ------------------------------------------------------------------- rute HTTP
def page(name):
    async def handler(request):
        return FileResponse(BASE / "static" / name, headers={"Cache-Control": "no-cache"})
    return handler


async def info(request):
    scheme = "https" if CFG["https"] else "http"
    return JSONResponse({
        "ip": STATE["ip"], "phone_url": f"{scheme}://{STATE['ip']}:{CFG['port']}/phone",
        "phones": hub.count("phone"), "laptops": hub.count("laptop"), "demo": CFG["demo"],
        "https": CFG["https"], "error": STATE["error"], "fps": STATE["fps"],
    })


async def activities(request):
    return JSONResponse({"activities": ACTIVITIES, "targets": APP_CFG["targets"], "calibration": APP_CFG["calibration"]})


async def video(request):
    async def gen():
        last = -1
        while True:
            if LATEST["jpeg"] is not None and LATEST["seq"] != last:
                last = LATEST["seq"]
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + LATEST["jpeg"] + b"\r\n"
            await asyncio.sleep(0.03)

    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-store"})


async def frame(request):
    if LATEST["jpeg"] is None:
        return PlainTextResponse("Frame kamera belum tersedia.", status_code=503)
    return Response(LATEST["jpeg"], media_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def post_cmd(request: Request):
    try:
        data = await request.json()
    except ValueError:
        return JSONResponse({"ok": False}, status_code=400)
    if isinstance(data, dict) and data.get("cmd"):
        CMDQ.put(data)
    return JSONResponse({"ok": True})


async def events(request: Request):
    role = request.query_params.get("role", "viewer")
    c = hub.add(role)

    async def gen():
        try:
            yield ": hello\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    await asyncio.wait_for(c.wake.wait(), 10)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                for m in c.drain():
                    yield f"data: {m}\n\n"
        finally:
            hub.remove(c)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    c = hub.add(ws.query_params.get("role", "viewer"))

    async def sender():
        while True:
            await c.wake.wait()
            for m in c.drain():
                await ws.send_text(m)

    async def receiver():
        while True:
            msg = await ws.receive_text()
            try:
                data = json.loads(msg)
            except ValueError:
                continue
            if isinstance(data, dict) and data.get("cmd"):
                CMDQ.put(data)

    tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        hub.remove(c)


async def api_sessions(request):
    return JSONResponse({"sessions": reporting.load_sessions()})


async def api_sessions_csv(request):
    return Response(reporting.sessions_csv(reporting.load_sessions()), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="kinetra-sesi.csv"'})


async def api_session_samples(request):
    p = reporting.session_samples_path(request.path_params["sid"])
    if not p:
        return PlainTextResponse("tidak ditemukan", status_code=404)
    return FileResponse(p, media_type="text/csv", filename=p.name)


async def api_raw(request):
    return JSONResponse({"files": reporting.list_raw()})


async def healthz(request):
    return PlainTextResponse("ok")


routes = [
    Route("/", page("index.html")),
    Route("/phone", page("phone.html")),
    Route("/report", page("report.html")),
    Route("/info", info),
    Route("/api/activities", activities),
    Route("/video", video),
    Route("/frame", frame),
    Route("/cmd", post_cmd, methods=["POST"]),
    Route("/events", events),
    WebSocketRoute("/ws", ws_endpoint),
    Route("/api/sessions", api_sessions),
    Route("/api/sessions.csv", api_sessions_csv),
    Route("/api/session/{sid}.csv", api_session_samples),
    Route("/api/raw", api_raw),
    Route("/healthz", healthz),
    Mount("/static", StaticFiles(directory=BASE / "static"), name="static"),
]
app = Starlette(routes=routes, lifespan=lifespan)


# ----------------------------------------------------------------------- https
def make_cert(ip):
    """Sertifikat tanda-tangan-sendiri untuk IP laptop (agar giroskop HP boleh dipakai)."""
    d = reporting.DATA / "cert"
    d.mkdir(parents=True, exist_ok=True)
    crt, key, stamp = d / "server.crt", d / "server.key", d / "ip.txt"
    if crt.exists() and key.exists() and stamp.exists() and stamp.read_text().strip() == ip:
        return str(crt), str(key)
    try:
        import datetime
        import ipaddress

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID

        k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Kinetra lokal")])
        san = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(ip)))
        except ValueError:
            pass
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=825))
                .add_extension(x509.SubjectAlternativeName(san), critical=False)
                .sign(k, hashes.SHA256()))
        key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                        serialization.NoEncryption()))
        crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    except ImportError:
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
                        "-out", str(crt), "-days", "825", "-subj", "/CN=Kinetra",
                        "-addext", f"subjectAltName=DNS:localhost,IP:127.0.0.1,IP:{ip}"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    stamp.write_text(ip)
    return str(crt), str(key)


def main():
    global APP_CFG
    ap = argparse.ArgumentParser(description="Server Kinetra")
    ap.add_argument("--cam", type=int, default=0, help="nomor webcam (default 0)")
    ap.add_argument("--demo", action="store_true", help="tangan palsu, tanpa webcam")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--https", action="store_true", help="HTTPS tanda-tangan-sendiri (perlu untuk giroskop HP)")
    ap.add_argument("--no-browser", action="store_true", help="jangan buka browser otomatis (default: buka bila dari installer)")
    ap.add_argument("--open", action="store_true", help="buka browser otomatis")
    a = ap.parse_args()
    CFG.update(cam=a.cam, demo=a.demo, port=a.port, width=a.width, height=a.height, https=a.https,
               open=(a.open or FROZEN) and not a.no_browser)
    APP_CFG = load_cfg()
    kw = {}
    if a.https:
        try:
            kw["ssl_certfile"], kw["ssl_keyfile"] = make_cert(lan_ip())
        except Exception as e:
            print("!! Gagal membuat sertifikat HTTPS:", e)
            sys.exit(1)
    uvicorn.run(app, host="0.0.0.0", port=a.port, log_level="warning", **kw)


if __name__ == "__main__":
    main()
else:
    APP_CFG = load_cfg()
