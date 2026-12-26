#!/usr/bin/env python3
"""WorkSpaceHub - may chu demo chay 1 lenh, khong can cai thu vien.

    python3 demo-server/server.py        ->  http://localhost:8080

File nay la API Gateway, dong thoi khoi dong cac service thanh TIEN TRINH RIENG:
    eureka :8761 | infra (RabbitMQ + Redis gia lap) :8762
    user :8081 | space :8082 | booking :8083, :8093, :8103 | payment :8084 | notification :8085
Nhom 14: Vu Cong Canh, Nguyen Ngoc Tu, Le Viet Hung
"""
import glob
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "services"))
from common import (BASE_PORT, DATA_DIR, EUREKA_PORT, HOST, INFRA_PORT, ApiError, App, CircuitBreaker,  # noqa: E402
                    Raw, call, call_service, get_offset, infra, jwt_encode, set_offset)

SERVICES = {  # ten -> (file, cac port)
    "user-service": ("user_service.py", [BASE_PORT + 1]),
    "space-service": ("space_service.py", [BASE_PORT + 2]),
    "booking-service": ("booking_service.py", [BASE_PORT + 3, BASE_PORT + 13, BASE_PORT + 23]),
    "payment-service": ("payment_service.py", [BASE_PORT + 4]),
    "notification-service": ("notification_service.py", [BASE_PORT + 5]),
}
PLATFORM = [("eureka_server.py", EUREKA_PORT), ("infra_server.py", INFRA_PORT)]
processes = {}  # port -> Popen
proc_lock = threading.Lock()


# ======================================================== Quan ly tien trinh
def spawn(script, port):
    env = dict(os.environ, WSH_CHILD="1", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    processes[port] = subprocess.Popen([sys.executable, os.path.join(ROOT, "services", script), str(port)], env=env)


def start_service(name):
    script, ports = SERVICES[name]
    with proc_lock:
        for port in ports:
            if port not in processes or processes[port].poll() is not None:
                spawn(script, port)


def stop_service(name):
    with proc_lock:
        for port in SERVICES[name][1]:
            if port in processes:
                processes[port].kill()
                processes[port].wait()


def stop_all():
    for p in processes.values():
        if p.poll() is None:
            p.terminate()


# =============================================================== API Gateway
gateway = App("api-gateway")
ROUTES = [("/api/v1/auth", "user-service"), ("/api/v1/users", "user-service"),
          ("/api/v1/branches", "space-service"), ("/api/v1/services", "space-service"),
          ("/api/v1/maintenances", "space-service"),
          ("/api/v1/spaces", "space-service"),
          ("/api/v1/bookings", "booking-service"), ("/api/v1/reports", "booking-service"),
          ("/api/v1/payments", "payment-service"), ("/api/v1/notifications", "notification-service")]
PUBLIC = [("*", "/api/v1/auth/"), ("GET", "/api/v1/spaces"), ("GET", "/api/v1/branches"), ("GET", "/api/v1/services"),
          ("POST", "/api/v1/payments/webhook/")]
breakers = {name: CircuitBreaker() for name in SERVICES}
RATE, BURST = 100, 200  # token bucket: 100 request/giay, don toi da 200
buckets = {}
bucket_lock = threading.Lock()


def rate_limit(key):
    with bucket_lock:
        tokens, last = buckets.get(key, (BURST, time.time()))
        tokens = min(BURST, tokens + (time.time() - last) * RATE)
        if tokens < 1:
            raise ApiError(429, "Quá nhiều yêu cầu, vui lòng thử lại sau.")
        buckets[key] = (tokens - 1, time.time())


def apply_current_role(req):
    """Vai tro hoac hang vua bi doi thi ky lai JWT voi gia tri moi truoc khi chuyen tiep."""
    try:
        now_ = infra("POST", "/redis/get", {"key": "authz:" + req.user["sub"]})["value"]
    except OSError:
        return None
    if now_ and now_.get("status") == "LOCKED":
        raise ApiError(401, "Tài khoản đã bị khóa.")
    if not now_ or all(req.user.get(k) == v for k, v in now_.items()):
        return None
    return "Bearer " + jwt_encode(dict(req.user, **now_), max(1, req.user["exp"] - int(time.time())))


def forward(req):
    """Dinh tuyen + xac thuc JWT + rate limit + circuit breaker + load balancing."""
    service = next((s for p, s in ROUTES if req.path == p or req.path.startswith(p + "/")), None)
    if not service:
        raise ApiError(404, "Gateway không có route cho " + req.path)
    public = any(m in ("*", req.method) and req.path.startswith(p) for m, p in PUBLIC)
    gateway.authenticate(req, None)
    if not public and not req.user:
        raise ApiError(401, "Gateway: cần đăng nhập (thiếu JWT).")
    rate_limit(req.user["sub"] if req.user else "anonymous")
    headers = {k: req.headers[k] for k in ("Authorization", "X-Signature") if k in req.headers}
    fresh = apply_current_role(req) if req.user else None
    if fresh:
        headers["Authorization"] = fresh
    try:
        return breakers[service].run(lambda: call_service(
            service, req.method, req.full_path, req.raw or None, headers, timeout=8))
    except (OSError, ApiError):
        raise ApiError(503, "%s không phản hồi." % service, circuit=breakers[service].state)


@gateway.route("GET", "/api/v1/system/services")
def system_services(req):
    try:
        apps = call(EUREKA_PORT, "GET", "/eureka/apps")[1]
    except OSError:
        apps = {}
    return [{"name": n, "status": "UP" if apps.get(n) else "DOWN", "instances": apps.get(n, []),
             "circuit": breakers[n].state} for n in SERVICES]


# --------------------------------------------------- Chi co o may chu demo
@gateway.route("GET", "/api/v1/demo/info")
def demo_info(req):
    from common import iso, now
    return dict(infra("GET", "/events"), now=iso(now()), offset=get_offset())


@gateway.route("POST", "/api/v1/demo/services/{name}/{action}")
def demo_service(req, name, action):
    if name not in SERVICES or action not in ("start", "stop"):
        raise ApiError(404, "Không có service hoặc thao tác này.")
    (start_service if action == "start" else stop_service)(name)
    return {"service": name, "action": action}


@gateway.route("POST", "/api/v1/demo/clock")
def demo_clock(req):
    """addSeconds: tua them; at: nhay toi mot thoi diem; reset: ve gio that."""
    from common import iso, now, parse_time
    b = req.body
    if b.get("reset"):
        set_offset(0)
    elif b.get("at"):
        set_offset(get_offset() + (parse_time(b["at"]) - now()).total_seconds())
    else:
        set_offset(get_offset() + float(b.get("addSeconds", 0)))
    infra("POST", "/clock", {"offset": get_offset()})
    return {"now": iso(now()), "offset": get_offset()}


@gateway.route("POST", "/api/v1/demo/stress-test")
def stress_test(req):
    """Ban N request HTTP that, dong thoi, di qua gateway vao 3 replica booking-service."""
    body, auth = req.body, req.headers.get("Authorization") or ""
    count = max(1, min(int(body.get("threads", 50)), 100))
    payload = {k: body.get(k) for k in ("spaceId", "startTime", "endTime")}
    barrier = threading.Barrier(count)

    def shoot(_):
        barrier.wait()
        return call(gateway.port, "POST", "/api/v1/bookings", payload, {"Authorization": auth}, timeout=20)

    t0 = time.perf_counter()
    with ThreadPoolExecutor(count) as pool:
        results = list(pool.map(shoot, range(count)))
    layers = {}
    for status, data in results:
        if status == 409:
            layers[data.get("blockedBy")] = layers.get(data.get("blockedBy"), 0) + 1
    created = [d for s, d in results if s == 201]
    conflicts = sum(1 for s, _ in results if s == 409)
    return {"total": count, "created": len(created), "conflict": conflicts,
            "other": count - len(created) - conflicts,
            "otherErrors": sorted({str(d.get("error")) for s, d in results if s not in (201, 409)}),
            "blockedBy": layers, "elapsedMs": round((time.perf_counter() - t0) * 1000),
            "winner": created[0]["bookingCode"] if created else None}


@gateway.route("POST", "/api/v1/demo/sample", "report:view")
def demo_sample(req):
    """Nap don mau: moi service tu ghi vao database cua minh."""
    try:
        _, users = call_service("user-service", "POST", "/internal/sample")
        _, payments = call_service("booking-service", "POST", "/internal/sample", {"userIds": users}, timeout=8)
        call_service("payment-service", "POST", "/internal/sample", {"payments": payments}, timeout=8)
    except OSError:
        raise ApiError(503, "Cần User, Space, Booking và Payment Service đang chạy để nạp đơn mẫu.")
    return {"added": len(payments)}


@gateway.route("POST", "/api/v1/demo/reset")
def demo_reset(req):
    set_offset(0)
    infra("POST", "/internal/reset")
    skipped = []
    for name in ("user-service", "space-service", "booking-service", "payment-service", "notification-service"):
        try:
            call_service(name, "POST", "/internal/reset")
        except OSError:
            skipped.append(name)
    return {"status": "ok", "skipped": skipped}


def static(name, ctype):
    def fn(req):
        with open(os.path.join(ROOT, "static", name), "rb") as f:
            return Raw(f.read(), ctype)
    return fn


gateway.route("GET", "/")(static("index.html", "text/html; charset=utf-8"))
gateway.route("GET", "/index.html")(static("index.html", "text/html; charset=utf-8"))
gateway.route("GET", "/qr.js")(static("qr.js", "text/javascript; charset=utf-8"))
gateway.route("GET", "/fonts.css")(static("fonts.css", "text/css; charset=utf-8"))

_dispatch = gateway.dispatch


def dispatch(req):
    path = req.path
    if path.startswith("/api/") and not path.startswith(("/api/v1/demo/", "/api/v1/system/")):
        return forward(req)
    return _dispatch(req)


gateway.dispatch = dispatch
gateway.handle_offset = lambda req: None  # client ngoai khong duoc doi dong ho


# ================================================================ Khoi dong
def check_ports():
    busy = []
    for port in [BASE_PORT, EUREKA_PORT, INFRA_PORT] + [p for _, ps in SERVICES.values() for p in ps]:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex((HOST, port)) == 0:
                busy.append(str(port))
    if busy:
        sys.exit("Port đang bận: %s.\nTắt chương trình đang dùng, hoặc chạy với cổng khác: PORT=9080 python3 "
                 "demo-server/server.py" % ", ".join(busy))


def wait_ready():
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            apps = call(EUREKA_PORT, "GET", "/eureka/apps")[1]
            if all(len(apps.get(n, [])) == len(ps) for n, (_, ps) in SERVICES.items()):
                return True
        except OSError:
            pass
        time.sleep(0.2)
    return False


def main():
    check_ports()
    for f in glob.glob(os.path.join(DATA_DIR, "*.db*")):  # moi lan chay la du lieu moi
        os.remove(f)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        for script, port in PLATFORM:
            spawn(script, port)
        time.sleep(0.5)
        for name in SERVICES:
            start_service(name)

        def announce():
            ok = wait_ready()
            print("\n  WorkSpaceHub %s:  http://localhost:%d" % (
                "đã sẵn sàng" if ok else "CHƯA đủ service, xem lỗi phía trên", BASE_PORT))
            print("  Service Registry:         http://localhost:%d" % EUREKA_PORT)
            print("  Database từng service:    %s" % DATA_DIR)
            print("  Nhấn Ctrl+C để dừng.\n", flush=True)
        threading.Thread(target=announce, daemon=True).start()
        gateway.serve(BASE_PORT, register=False)
    finally:
        stop_all()


if __name__ == "__main__":
    main()
