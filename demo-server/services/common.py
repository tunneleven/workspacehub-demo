"""Phan dung chung cho cac service demo (chi dung thu vien chuan Python 3.9+).

Tuong ung ben Spring Boot:
  App/route        -> Spring MVC + Spring Security (JWT, RBAC)
  EurekaClient     -> spring-cloud-starter-netflix-eureka-client
  CircuitBreaker   -> Resilience4j
  Outbox, Consumer -> Transactional Outbox + @RabbitListener
"""
import base64
import contextlib
import hashlib
import hmac
import http.client
import json
import os
import re
import sqlite3
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
BASE_PORT = int(os.environ.get("PORT", "8080"))
EUREKA_PORT = BASE_PORT + 681   # 8761
INFRA_PORT = BASE_PORT + 682    # 8762: gia lap RabbitMQ + Redis
DATA_DIR = os.environ.get("WSH_DATA_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
JWT_SECRET = os.environ.get("JWT_SECRET", "workspacehub-demo-secret-key-at-least-32-bytes").encode()
VN_TZ = timezone(timedelta(hours=7))


class ApiError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


# ---------------------------------------------------------------- Dong ho demo
# Cho phep "tua" thoi gian de demo giu cho 10 phut, no-show, hoan tien 50%...
_offset = 0.0


def set_offset(seconds):
    global _offset
    _offset = float(seconds)


def get_offset():
    return _offset


def now():
    return datetime.now(timezone.utc) + timedelta(seconds=_offset)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value, field="time"):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(400, "%s không đúng định dạng ISO-8601." % field)
    return dt if dt.tzinfo else dt.replace(tzinfo=VN_TZ)


# ------------------------------------------------------------------------- JWT
def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def jwt_encode(claims, ttl_seconds):
    claims = dict(claims, iat=int(time.time()), exp=int(time.time()) + ttl_seconds)
    head = _b64(b'{"alg":"HS256","typ":"JWT"}') + "." + _b64(json.dumps(claims).encode())
    return head + "." + _b64(hmac.new(JWT_SECRET, head.encode(), hashlib.sha256).digest())


def jwt_decode(token):
    try:
        head, _, sig = token.rpartition(".")
        good = hmac.new(JWT_SECRET, head.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(good, _unb64(sig)):
            raise ValueError
        claims = json.loads(_unb64(head.split(".")[1]))
        if claims["exp"] < time.time():
            raise ApiError(401, "Token đã hết hạn.")
        return claims
    except ApiError:
        raise
    except Exception:
        raise ApiError(401, "Token không hợp lệ.")


# ----------------------------------------------------------------- HTTP client
def call(port, method, path, body=None, headers=None, timeout=2.0):
    """Tra ve (status, json). Loi mang nem OSError."""
    h = {"Content-Type": "application/json", "X-Demo-Offset": str(_offset)}
    h.update(headers or {})
    data = body if isinstance(body, bytes) else (None if body is None else json.dumps(body).encode())
    con = http.client.HTTPConnection(HOST, port, timeout=timeout)
    try:
        con.request(method, path, data, h)
        res = con.getresponse()
        raw = res.read()
        return res.status, (json.loads(raw) if raw else None)
    except http.client.HTTPException as e:
        raise OSError(str(e))
    finally:
        con.close()


def infra(method, path, body=None, timeout=3.0):
    return call(INFRA_PORT, method, path, body, timeout=timeout)[1]


class CircuitBreaker:
    """CLOSED -> (3 loi lien tiep) -> OPEN -> (5 giay) -> HALF_OPEN -> CLOSED."""

    def __init__(self, threshold=3, open_seconds=5):
        self.threshold, self.open_seconds = threshold, open_seconds
        self.failures, self.opened_at = 0, 0.0
        self.lock = threading.Lock()

    @property
    def state(self):
        if self.failures < self.threshold:
            return "CLOSED"
        return "OPEN" if time.time() - self.opened_at < self.open_seconds else "HALF_OPEN"

    def run(self, fn):
        if self.state == "OPEN":
            raise ApiError(503, "Circuit Breaker đang OPEN.", circuit="OPEN")
        try:
            result = fn()
        except OSError:
            with self.lock:
                self.failures += 1
                self.opened_at = time.time()
            raise
        with self.lock:
            self.failures = 0
        return result


_rr = {}
_apps_cache = {"at": 0.0, "apps": {}}


def discover(service):
    """Hoi Eureka danh sach instance, xoay vong round-robin."""
    if time.time() - _apps_cache["at"] > 0.5:
        try:
            _apps_cache["apps"] = call(EUREKA_PORT, "GET", "/eureka/apps")[1]
            _apps_cache["at"] = time.time()
        except OSError:
            pass  # Eureka chet: dung danh sach da cache, giong Ribbon/LoadBalancer
    ports = [i["port"] for i in _apps_cache["apps"].get(service, [])]
    if not ports:
        raise ConnectionRefusedError("Không có instance nào của " + service)
    _rr[service] = _rr.get(service, 0) + 1
    k = _rr[service] % len(ports)
    return ports[k:] + ports[:k]


def call_service(service, method, path, body=None, headers=None, timeout=2.0):
    """Goi REST noi bo. Instance tu choi ket noi thi thu instance ke tiep."""
    last = None
    for port in discover(service):
        try:
            return call(port, method, path, body, headers, timeout)
        except ConnectionRefusedError as e:
            last = e
    raise last


def with_retry(fn, retries=2):
    for attempt in range(retries + 1):
        try:
            return fn()
        except OSError:
            if attempt == retries:
                raise
            time.sleep(0.1)


# ---------------------------------------------------------------------- SQLite
class Database:
    """Moi service mot file rieng (Database-per-Service)."""

    def __init__(self, name, schema):
        os.makedirs(DATA_DIR, exist_ok=True)
        self.path = os.path.join(DATA_DIR, name + ".db")
        con = self._open()
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(schema)
        con.close()

    def _open(self):
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        return con

    @contextlib.contextmanager
    def tx(self):
        con = self._open()
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def query(self, sql, args=()):
        con = self._open()
        try:
            return [dict(r) for r in con.execute(sql, args)]
        finally:
            con.close()


# ------------------------------------------- Transactional Outbox + Idempotency
MESSAGING_SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox_events(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, aggregate_id TEXT,
  event_type TEXT, payload TEXT, published INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS processed_events(event_id TEXT PRIMARY KEY);
"""


def outbox_add(con, event_type, aggregate_id, payload):
    """Ghi su kien cung transaction voi du lieu nghiep vu."""
    con.execute("INSERT INTO outbox_events(id,aggregate_id,event_type,payload) VALUES(?,?,?,?)",
                (str(uuid.uuid4()), aggregate_id, event_type, json.dumps(payload)))


def start_outbox_relay(db, publisher):
    def loop():
        while True:
            try:
                if db.query("SELECT 1 FROM outbox_events WHERE published=0 LIMIT 1"):
                    with db.tx() as con:
                        rows = con.execute("SELECT * FROM outbox_events WHERE published=0 "
                                           "ORDER BY seq LIMIT 50").fetchall()
                        for r in rows:
                            infra("POST", "/publish", {
                                "eventId": r["id"], "routingKey": r["event_type"],
                                "publisher": publisher, "payload": json.loads(r["payload"])})
                            con.execute("UPDATE outbox_events SET published=1 WHERE seq=?", (r["seq"],))
            except Exception as e:  # broker/DB tam thoi loi: vong sau gui lai (at-least-once)
                print("[outbox]", e, file=sys.stderr)
            time.sleep(0.15)
    threading.Thread(target=loop, daemon=True).start()


def start_consumer(db, queue, keys, handler):
    """handler(con, routing_key, payload) chay trong 1 transaction, chong xu ly trung."""
    def loop():
        bound = False
        while True:
            try:
                if not bound:
                    infra("POST", "/queues/" + queue, {"keys": keys})
                    bound = True
                msg = infra("GET", "/queues/" + queue + "/next", timeout=5)
                if not msg:
                    continue
            except OSError:
                bound = False
                time.sleep(0.5)
                continue
            action = "ack"
            try:
                with db.tx() as con:
                    fresh = con.execute("INSERT OR IGNORE INTO processed_events VALUES(?)",
                                        (msg["eventId"],)).rowcount
                    if fresh:
                        handler(con, msg["routingKey"], msg["payload"])
            except Exception:
                traceback.print_exc()
                action = "nack"
            try:
                infra("POST", "/queues/%s/%s" % (queue, action), {"tag": msg["tag"]})
            except OSError:
                pass  # khong ack duoc thi broker giao lai, idempotency se bo qua
    threading.Thread(target=loop, daemon=True).start()


def every(seconds, fn):
    """Tuong ung @Scheduled. Dong bo dong ho demo truoc moi lan chay."""
    def loop():
        while True:
            time.sleep(seconds)
            try:
                set_offset(infra("GET", "/clock")["offset"])
                fn()
            except OSError:
                pass
            except Exception:
                traceback.print_exc()
    threading.Thread(target=loop, daemon=True).start()


# ----------------------------------------------------------------- HTTP server
class Request:
    def __init__(self, method, path, query, raw, headers):
        self.method, self.path, self.query = method, path, query
        self.raw, self.headers, self.user, self.params = raw, headers, None, ()

    @property
    def body(self):
        try:
            data = json.loads(self.raw or b"{}")
        except ValueError:
            raise ApiError(400, "Body không phải JSON hợp lệ.")
        if not isinstance(data, dict):
            raise ApiError(400, "Body phải là JSON object.")
        return data

    def need(self, *names):
        body = self.body
        missing = [n for n in names if body.get(n) in (None, "")]
        if missing:
            raise ApiError(400, "Thiếu trường: " + ", ".join(missing))
        return [body[n] for n in names]

    def can(self, permission):
        """permission co the gom nhieu quyen cach nhau bang |, chi can mot quyen."""
        return bool(self.user) and any(p in self.user["permissions"] for p in permission.split("|"))

    # Pham vi du lieu: JWT co "branches" la None (toan he thong) hoac danh sach chi nhanh duoc giao.
    # Danh sach rong thi khong thay gi. Quyen tra loi "duoc lam gi", pham vi tra loi "tren du lieu nao".
    def in_scope(self, branch_id):
        allowed = self.user["branches"]
        return allowed is None or (branch_id is not None and branch_id in allowed)

    def must_scope(self, branch_id):
        if not self.in_scope(branch_id):
            raise ApiError(403, "Dữ liệu này thuộc chi nhánh khác, ngoài phạm vi của bạn.")

    def must_be_global(self, what):
        if self.user["branches"] is not None:
            raise ApiError(403, what + " dùng chung cho mọi chi nhánh, cần vai trò có phạm vi toàn hệ thống.")

    def scope_sql(self):
        """Dieu kien SQL loc theo cot branch_id, kem tham so."""
        allowed = self.user["branches"]
        if allowed is None:
            return "1=1", ()
        return "branch_id IN (%s)" % ",".join("?" * len(allowed)), tuple(allowed)


# ================================================================ RBAC
# Vai tro gom nhung quyen nao nam trong user_db va sua duoc tren trang Quan tri. JWT mang san danh sach
# quyen, nen cac service chi hoi "co quyen X khong" va khong can biet ten vai tro.
BASE_PERMISSIONS = ("profile:own", "booking:own", "payment:own", "notification:own")  # vai tro nao cung co
STAFF_PERMISSIONS = ("report:view", "booking:all", "payment:all", "notification:all", "space:manage",
                     "branch:manage", "member:manage", "user:manage", "role:manage")
# Du lieu cua ca he thong, khong thuoc chi nhanh nao: vai tro theo chi nhanh khong duoc nhan cac quyen nay
GLOBAL_PERMISSIONS = ("branch:manage", "member:manage", "user:manage", "role:manage")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256


class App:
    def __init__(self, name):
        self.name, self.routes = name, []
        self.port = BASE_PORT

    def route(self, method, pattern, permission=None):
        """permission=None: cong khai. Nguoc lai vai tro trong JWT phai co quyen nay."""
        regex = re.compile("^" + re.sub(r"\{\w+\}", r"([^/]+)", pattern) + "$")

        def deco(fn):
            self.routes.append((method, regex, permission, fn))
            return fn
        return deco

    def authenticate(self, req, permission):
        auth = req.headers.get("Authorization") or ""
        if auth.startswith("Bearer "):
            req.user = jwt_decode(auth[7:])
            if "permissions" not in req.user or "branches" not in req.user:
                raise ApiError(401, "Phiên đăng nhập kiểu cũ, cần đăng nhập lại.")
        if permission is not None:
            if not req.user:
                raise ApiError(401, "Cần đăng nhập (thiếu JWT).")
            if not req.can(permission):
                raise ApiError(403, "Vai trò %s không có quyền thực hiện thao tác này." % req.user["roleName"])

    def dispatch(self, req):
        for method, regex, permission, fn in self.routes:
            m = regex.match(req.path)
            if m and method == req.method:
                self.authenticate(req, permission)
                req.params = m.groups()
                result = fn(req, *m.groups())
                return result if isinstance(result, tuple) else (200, result)
        raise ApiError(404, "Không có endpoint %s %s" % (req.method, req.path))

    def handle_offset(self, req):
        if "X-Demo-Offset" in req.headers:
            set_offset(req.headers["X-Demo-Offset"])

    def serve(self, port, register=True):
        app = self
        self.port = port

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _run(self):
                url = urlparse(self.path)
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                req = Request(self.command, url.path, query, raw, self.headers)
                req.full_path = self.path
                try:
                    app.handle_offset(req)
                    status, data = app.dispatch(req)
                except ApiError as e:
                    status, data = e.status, dict(e.extra, error=str(e))
                except Exception:
                    traceback.print_exc()
                    status, data = 500, {"error": "Lỗi nội bộ ở " + app.name}
                ctype = "application/json; charset=utf-8"
                if isinstance(data, Raw):
                    ctype, out = data.ctype, data.data
                else:
                    out = json.dumps(data, ensure_ascii=False).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(out)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(out)
                except OSError:
                    pass

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _run

        server = Server((HOST, port), Handler)
        if register:
            self._register()
        self._die_with_parent()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

    def _register(self):
        def beat():
            while True:
                try:
                    call(EUREKA_PORT, "POST", "/eureka/apps/" + self.name,
                         {"port": self.port, "pid": os.getpid()})
                except OSError:
                    pass
                time.sleep(1)
        threading.Thread(target=beat, daemon=True).start()

    @staticmethod
    def _die_with_parent():
        parent = os.getppid()

        def watch():
            while os.getppid() == parent:
                time.sleep(1)
            os._exit(0)
        if os.environ.get("WSH_CHILD"):
            threading.Thread(target=watch, daemon=True).start()


class Raw:
    def __init__(self, data, ctype):
        self.data, self.ctype = data, ctype


def port_from_argv(default_offset):
    return int(sys.argv[1]) if len(sys.argv) > 1 else BASE_PORT + default_offset
