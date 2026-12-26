"""Booking Service (booking_db + Redis lock): FR-05..FR-10, FR-14, Saga choreography.

Chong dat trung 3 lop:
  1. Redis lock theo tung slot 30 phut (SETNX, TTL 10 giay)
  2. Rang buoc o CSDL: trigger chan khoang thoi gian giao nhau (Postgres: EXCLUDE USING gist)
  3. Optimistic lock bang cot version
"""
import json
import secrets
import sqlite3
import uuid
from datetime import timedelta

from common import (MESSAGING_SCHEMA, VN_TZ, ApiError, App, CircuitBreaker, Database,
                    call_service, every, infra, iso, now, outbox_add, parse_time, port_from_argv,
                    start_consumer, start_outbox_relay, with_retry)
from booking_domain import price_services, quote, state_of

app = App("booking-service")
HOLD = timedelta(minutes=10)
NO_SHOW = timedelta(minutes=15)
SLOT = timedelta(minutes=30)
MAX_HOURS = {"MEETING_ROOM": 12, "HOT_DESK": 24, "PRIVATE_OFFICE": 24 * 7}
PROVIDERS = ("VNPAY", "STRIPE", "MOMO")

OVERLAP = """SELECT 1 FROM bookings WHERE space_id=NEW.space_id AND id<>NEW.id
    AND status IN ('PENDING_HOLD','CONFIRMED','CHECKED_IN')
    AND start_time < NEW.end_time AND end_time > NEW.start_time"""
db = Database("booking_db", MESSAGING_SCHEMA + """
CREATE TABLE IF NOT EXISTS bookings(
  id TEXT PRIMARY KEY, booking_code TEXT UNIQUE NOT NULL, user_id TEXT NOT NULL, space_id TEXT NOT NULL,
  start_time TEXT NOT NULL, end_time TEXT NOT NULL, total_amount INTEGER NOT NULL, status TEXT NOT NULL,
  qr_token TEXT, pricing_strategy TEXT, payment_provider TEXT, refund_pct INTEGER DEFAULT 0,
  refund_amount INTEGER DEFAULT 0, cancel_reason TEXT, version INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, services TEXT NOT NULL DEFAULT '[]',
  maintenance_id TEXT, branch_id TEXT, CHECK(end_time > start_time));
CREATE INDEX IF NOT EXISTS idx_booking_slot ON bookings(space_id, start_time, end_time);
CREATE TRIGGER IF NOT EXISTS no_double_booking BEFORE INSERT ON bookings
WHEN EXISTS (%s) BEGIN SELECT RAISE(ABORT, 'no_double_booking'); END;
-- Ban sao lich bao tri tu Space Service, nhan qua su kien. active=0: phieu da dong
CREATE TABLE IF NOT EXISTS maintenance_windows(
  id TEXT PRIMARY KEY, space_id TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
  active INTEGER NOT NULL);
CREATE TRIGGER IF NOT EXISTS no_booking_in_maintenance BEFORE INSERT ON bookings
WHEN NEW.status='PENDING_HOLD' AND EXISTS (SELECT 1 FROM maintenance_windows WHERE space_id=NEW.space_id AND active=1
    AND start_time < NEW.end_time AND end_time > NEW.start_time)
BEGIN SELECT RAISE(ABORT, 'under_maintenance'); END;
""" % OVERLAP)
space_breaker = CircuitBreaker()


# ==================================================== Goi Space Service (OpenFeign)
def get_space(space_id):
    key = "cache:space:" + space_id
    try:
        status, data = space_breaker.run(lambda: with_retry(
            lambda: call_service("space-service", "GET", "/api/v1/spaces/" + space_id)))
        if status != 200:
            raise ApiError(status, data["error"])
        try:
            infra("POST", "/redis/set", {"key": key, "value": data, "ttl": 3600})
        except OSError:
            pass
        return data
    except (OSError, ApiError) as e:
        if isinstance(e, ApiError) and e.status != 503:
            raise
        try:  # fallback Redis cache
            cached = infra("POST", "/redis/get", {"key": key})["value"]
        except OSError:
            cached = None
        if cached:
            return cached
        raise ApiError(503, "Space Service tạm thời không phản hồi và chưa có dữ liệu cache.")


# ========================================================================= Tien ich
def view(b):
    return {"id": b["id"], "bookingCode": b["booking_code"], "userId": b["user_id"], "spaceId": b["space_id"],
            "branchId": b.get("branch_id"),
            "startTime": b["start_time"], "endTime": b["end_time"], "totalAmount": b["total_amount"],
            "status": b["status"], "qrToken": b["qr_token"], "pricingStrategy": b["pricing_strategy"],
            "paymentProvider": b["payment_provider"], "refundPct": b["refund_pct"],
            "refundAmount": b["refund_amount"], "cancelReason": b["cancel_reason"], "version": b["version"],
            "createdAt": b["created_at"], "services": json.loads(b["services"]),
            "maintenanceId": b.get("maintenance_id"), "paymentUrl": "/api/v1/payments/checkout/" + b["id"]}


def load(con, booking_id):
    row = con.execute("SELECT * FROM bookings WHERE id=?", (booking_id,)).fetchone()
    if not row:
        raise ApiError(404, "Không tìm thấy đơn đặt chỗ.")
    b = dict(row)
    b["start"], b["end"] = parse_time(b["start_time"]), parse_time(b["end_time"])
    return b


def save(con, b):
    """Lop 3 - optimistic lock: chi ghi khi version chua bi luong khac thay doi."""
    done = con.execute(
        "UPDATE bookings SET status=?, qr_token=?, refund_pct=?, refund_amount=?, cancel_reason=?, "
        "version=version+1 WHERE id=? AND version=?",
        (b["status"], b["qr_token"], b["refund_pct"], b["refund_amount"], b["cancel_reason"],
         b["id"], b["version"])).rowcount
    if not done:
        raise ApiError(409, "Đơn vừa bị luồng khác cập nhật (Optimistic Lock).", blockedBy="OPTIMISTIC_LOCK")
    b["version"] += 1


def emit(con, event_type, b, **extra):
    outbox_add(con, event_type, b["id"], dict({
        "bookingId": b["id"], "bookingCode": b["booking_code"], "userId": b["user_id"],
        "amount": b["total_amount"], "provider": b["payment_provider"], "branchId": b["branch_id"]}, **extra))


def emit_cancelled(con, b, refund_amount=None):
    amount = b["refund_amount"] if refund_amount is None else refund_amount
    emit(con, "booking.cancelled", b, reason=b["cancel_reason"], status=b["status"],
         refundPct=b["refund_pct"], refundAmount=amount)


def check_owner(req, b):
    if b["user_id"] != req.user["sub"] and not (req.can("booking:all") and req.in_scope(b["branch_id"])):
        raise ApiError(403, "Đơn này không thuộc về bạn.")


def read_slot(space_id, start_text, end_text):
    """BR-01: boi so 30 phut, toi thieu 30 phut, Meeting Room toi da 12 gio."""
    start, end = parse_time(start_text, "startTime"), parse_time(end_text, "endTime")
    if end <= start:
        raise ApiError(400, "endTime phải sau startTime.")
    if any(t.minute % 30 or t.second or t.microsecond for t in (start, end)):
        raise ApiError(400, "Khung giờ phải theo bội số 30 phút.")
    if start <= now():
        raise ApiError(400, "Không thể đặt chỗ trong quá khứ.")
    space = get_space(str(space_id))
    if space["status"] != "ACTIVE":
        raise ApiError(400, "Không gian đang ngừng phục vụ.")
    if end - start > timedelta(hours=MAX_HOURS[space["spaceType"]]):
        raise ApiError(400, "%s chỉ được đặt tối đa %d giờ mỗi đơn." % (
            space["spaceType"], MAX_HOURS[space["spaceType"]]))
    return space, start, end


def hours(start, end):
    return (end - start).total_seconds() / 3600


def slot_keys(space_id, start, end):
    keys = []
    while start < end:
        local = start.astimezone(VN_TZ)
        keys.append("lock:space:%s:%s:%s" % (space_id, local.strftime("%Y%m%d"), local.strftime("%H%M")))
        start += SLOT
    return keys


# ============================================================================== API
@app.route("GET", "/api/v1/bookings/quote", "booking:own")
def get_quote(req):
    q = req.query
    space, start, end = read_slot(q.get("spaceId", ""), q.get("startTime"), q.get("endTime"))
    services = price_services(space, [c for c in q.get("services", "").split(",") if c], hours(start, end))
    return quote(space["hourlyRate"], start, end, req.user["membership"], q.get("promoCode"), services)


@app.route("POST", "/api/v1/bookings", "booking:own")
def create(req):
    space_id, start_text, end_text = req.need("spaceId", "startTime", "endTime")
    provider = str(req.body.get("paymentProvider", "VNPAY")).upper()
    if provider not in PROVIDERS:
        raise ApiError(400, "Chưa hỗ trợ cổng thanh toán: " + provider)
    space, start, end = read_slot(space_id, start_text, end_text)
    codes = req.body.get("services") or []
    if not isinstance(codes, list):
        raise ApiError(400, "services phải là danh sách mã dịch vụ.")
    services = price_services(space, [str(c) for c in codes], hours(start, end))
    price = quote(space["hourlyRate"], start, end, req.user["membership"], req.body.get("promoCode"), services)

    keys, token = slot_keys(space["id"], start, end), secrets.token_hex(8)
    try:
        locked = infra("POST", "/redis/lock", {"keys": keys, "token": token, "ttl": 10})["acquired"]
    except OSError:
        locked = None  # Redis chet: van con lop 2 o CSDL bao ve
    if locked is False:
        raise ApiError(409, "Chỗ này đang được người khác giữ (Redis Lock).", blockedBy="REDIS_LOCK")
    try:
        b = {"id": str(uuid.uuid4()),
             "booking_code": "WSH-%s-%s" % (start.astimezone(VN_TZ).strftime("%Y%m%d"), secrets.token_hex(3).upper()),
             "user_id": req.user["sub"], "space_id": space["id"], "branch_id": space["branchId"],
             "start_time": iso(start), "end_time": iso(end),
             "total_amount": price["totalAmount"], "status": "PENDING_HOLD", "qr_token": None,
             "pricing_strategy": price["strategy"], "payment_provider": provider, "refund_pct": 0,
             "refund_amount": 0, "cancel_reason": None, "version": 0, "created_at": iso(now()),
             "services": json.dumps(services, ensure_ascii=False)}
        with db.tx() as con:
            con.execute("INSERT INTO bookings(%s) VALUES(%s)" % (",".join(b), ",".join("?" * len(b))),
                        tuple(b.values()))
            emit(con, "booking.created", b)
        return 201, view(b)
    except sqlite3.IntegrityError as e:
        if "under_maintenance" in str(e):
            raise ApiError(409, "Phòng bảo trì trong khung giờ này.", blockedBy="MAINTENANCE")
        if "no_double_booking" not in str(e):
            raise
        raise ApiError(409, "Phòng đã có đơn trùng khung giờ (ràng buộc CSDL).", blockedBy="DB_EXCLUSION")
    finally:
        if locked:
            try:
                infra("POST", "/redis/unlock", {"keys": keys, "token": token})
            except OSError:
                pass  # khoa tu het han sau 10 giay


@app.route("GET", "/api/v1/bookings", "booking:own")
def list_bookings(req):
    if req.can("booking:all"):
        where, args = req.scope_sql()
        rows = db.query("SELECT * FROM bookings WHERE user_id=? OR %s ORDER BY rowid DESC LIMIT 200" % where,
                        (req.user["sub"],) + args)
    else:
        rows = db.query("SELECT * FROM bookings WHERE user_id=? ORDER BY rowid DESC LIMIT 200", (req.user["sub"],))
    return [view(b) for b in rows]


def open_bookings(space_id, start, end):
    """Don con hieu luc giao voi mot khoang thoi gian cua phong."""
    return db.query("SELECT * FROM bookings WHERE space_id=? AND status IN ('PENDING_HOLD','CONFIRMED','CHECKED_IN') "
                    "AND start_time<? AND end_time>? ORDER BY start_time", (space_id, iso(end), iso(start)))


def read_range(req):
    return (req.query.get("spaceId", ""), parse_time(req.query.get("startTime"), "startTime"),
            parse_time(req.query.get("endTime"), "endTime"))


@app.route("GET", "/api/v1/bookings/impact", "space:manage")
def impact(req):
    """Xem truoc: lap phieu bao tri thi nhung don nao bi huy."""
    req.must_scope(get_space(req.query.get("spaceId", ""))["branchId"])
    return [{k: view(b)[k] for k in ("id", "bookingCode", "userId", "startTime", "endTime", "status", "totalAmount")}
            for b in open_bookings(*read_range(req))]


@app.route("GET", "/internal/bookings/customers")
def customers(req):
    """Khach tung dat o cac chi nhanh nay: User Service dung de nhan vien chi nhanh chi thay khach cua minh."""
    ids = req.query.get("branchIds", "").split(",")
    return [r["user_id"] for r in db.query("SELECT DISTINCT user_id FROM bookings WHERE branch_id IN (%s)" % (
        ",".join("?" * len(ids))), tuple(ids))]


@app.route("GET", "/internal/bookings/open")
def internal_open(req):
    return [{"status": b["status"], "endTime": b["end_time"]} for b in open_bookings(*read_range(req))]


@app.route("GET", "/api/v1/bookings/{id}", "booking:own")
def get_booking(req, booking_id):
    with db.tx() as con:
        b = load(con, booking_id)
    check_owner(req, b)
    return view(b)


@app.route("POST", "/api/v1/bookings/{id}/checkin", "booking:own")
def check_in(req, booking_id):
    with db.tx() as con:
        b = load(con, booking_id)
        check_owner(req, b)
        state_of(b).check_in(b, req.body.get("qrToken"), now())
        save(con, b)
    return view(b)


@app.route("POST", "/api/v1/bookings/{id}/cancel", "booking:own")
def cancel(req, booking_id):
    with db.tx() as con:
        b = load(con, booking_id)
        check_owner(req, b)
        state_of(b).cancel(b, str(req.body.get("reason") or "Khách hàng hủy đơn"), now())
        save(con, b)
        emit_cancelled(con, b)
    return view(b)


@app.route("GET", "/internal/bookings/busy")
def busy(req):
    limits = (iso(parse_time(req.query["endTime"])), iso(parse_time(req.query["startTime"])))
    rows = db.query("SELECT space_id FROM bookings WHERE status IN ('PENDING_HOLD','CONFIRMED','CHECKED_IN') "
                    "AND start_time<? AND end_time>? UNION SELECT space_id FROM maintenance_windows "
                    "WHERE active=1 AND start_time<? AND end_time>?", limits * 2)
    return [r["space_id"] for r in rows]


def open_hours(start, end):
    """So gio nam trong gio mo cua 07:00-22:00 cua khoang [start, end)."""
    total, day = 0.0, start.astimezone(VN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end:
        a, b = max(start, day + timedelta(hours=7)), min(end, day + timedelta(hours=22))
        total += max((b - a).total_seconds(), 0) / 3600
        day += timedelta(days=1)
    return total


@app.route("GET", "/api/v1/reports/occupancy", "report:view")
def occupancy(req):
    """FR-14: ty le lap day va doanh thu theo chi nhanh, loai phong (15 gio mo cua/ngay)."""
    start = parse_time(req.query["from"], "from") if req.query.get("from") else now()
    end = parse_time(req.query["to"], "to") if req.query.get("to") else start + timedelta(days=7)
    if end <= start:
        raise ApiError(400, "to phải sau from.")
    try:
        _, spaces = call_service("space-service", "GET", "/api/v1/spaces")
    except OSError:
        raise ApiError(503, "Space Service tạm thời không phản hồi.")
    rows = db.query("SELECT * FROM bookings WHERE qr_token IS NOT NULL AND start_time<? AND end_time>?",
                    (iso(end), iso(start)))
    spaces = [s for s in spaces if req.in_scope(s["branchId"])]
    windows = db.query("SELECT * FROM maintenance_windows WHERE active=1 AND start_time<? AND end_time>?",
                       (iso(end), iso(start)))
    capacity_hours = max((end - start).total_seconds() / 86400, 1) * 15
    groups = {}
    for s in spaces:
        g = groups.setdefault((s["branchName"], s["spaceType"]), {"hours": 0.0, "revenue": 0, "n": 0, "capacity": 0.0})
        if s["status"] == "ACTIVE":  # gio bao tri khong tinh vao cong suat
            g["capacity"] += max(capacity_hours - sum(
                open_hours(max(start, parse_time(w["start_time"])), min(end, parse_time(w["end_time"])))
                for w in windows if w["space_id"] == s["id"]), 0)
        for b in rows:
            if b["space_id"] != s["id"]:
                continue
            g["revenue"] += b["total_amount"] - b["refund_amount"]
            if b["status"] in ("CONFIRMED", "CHECKED_IN", "COMPLETED"):
                g["n"] += 1
                g["hours"] += (parse_time(b["end_time"]) - parse_time(b["start_time"])).total_seconds() / 3600
    return [{"branchName": k[0], "spaceType": k[1], "bookings": g["n"], "bookedHours": g["hours"],
             "occupancyRate": round(100 * g["hours"] / g["capacity"], 2) if g["capacity"] else 0,
             "capacityHours": g["capacity"], "revenue": g["revenue"]}
            for k, g in sorted(groups.items())]


# (ngay so voi hom nay, ma phong, gio bat dau, gio ket thuc, khach thu may, cong, ket qua)
SAMPLES = [
    (-7, "SP-A1", 9, 11, 0, "VNPAY", "OK"), (-7, "SP-HP1", 14, 16, 1, "MOMO", "OK"),
    (-6, "SP-A3", 10, 12, 2, "VNPAY", "OK"), (-6, "SP-HCM1", 8, 12, 3, "STRIPE", "OK"),
    (-5, "SP-A1", 14, 17, 1, "MOMO", "OK"), (-5, "SP-A2", 8, 12, 0, "VNPAY", "NO_SHOW"),
    (-4, "SP-HP1", 9, 11, 3, "VNPAY", "OK"), (-4, "SP-A3", 15, 17, 2, "STRIPE", "FAILED"),
    (-3, "SP-A1", 9, 12, 2, "VNPAY", "OK"), (-3, "SP-HCM1", 13, 18, 0, "STRIPE", "OK"),
    (-2, "SP-A2", 9, 17, 1, "MOMO", "OK"), (-2, "SP-A3", 9, 11, 3, "VNPAY", "REFUNDED"),
    (-1, "SP-A1", 10, 12, 0, "VNPAY", "OK"), (-1, "SP-HP1", 14, 17, 2, "MOMO", "OK"),
    (0, "SP-A3", 9, 11, 1, "VNPAY", "OK"), (0, "SP-HP1", 13, 16, 3, "MOMO", "OK"),
    (0, "SP-HCM1", 15, 19, 0, "STRIPE", "OK"), (0, "SP-A2", 18, 21, 2, "VNPAY", "OK"),
    (1, "SP-HP1", 9, 11, 0, "VNPAY", "OK"), (1, "SP-HCM1", 8, 12, 2, "STRIPE", "OK"),
    (2, "SP-A3", 14, 16, 1, "MOMO", "OK"), (2, "SP-HCM1", 9, 11, 3, "VNPAY", "REFUNDED"),
    (3, "SP-A2", 9, 17, 3, "VNPAY", "OK"), (4, "SP-HP1", 14, 17, 1, "MOMO", "OK"),
    (5, "SP-A3", 9, 12, 2, "STRIPE", "OK"), (6, "SP-HCM1", 13, 17, 0, "VNPAY", "OK"),
]


@app.route("POST", "/internal/sample")
def add_samples(req):
    """Don mau de xem trang Quan tri, ma MAU-xx. Khong phat su kien; goi lai khong tao trung."""
    _, spaces = call_service("space-service", "GET", "/api/v1/spaces")
    spaces = {s["code"]: s for s in spaces}
    t, added = now(), []
    today = t.astimezone(VN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    with db.tx() as con:
        for n, (day, code, h1, h2, who, provider, result) in enumerate(SAMPLES, 1):
            space = spaces.get(code)
            if not space:
                continue
            start, end = today + timedelta(days=day, hours=h1), today + timedelta(days=day, hours=h2)
            created = min(start - timedelta(days=1), t - timedelta(hours=5 * (len(SAMPLES) - n) + 1))
            price = quote(space["hourlyRate"], start, end)
            total, refund = price["totalAmount"], 0
            status = "COMPLETED" if end <= t else "CHECKED_IN" if start <= t else "CONFIRMED"
            reason = None
            if result == "NO_SHOW":
                status, reason = "EXPIRED", "No-show quá 15 phút"
            elif result == "FAILED":
                status, reason = "CANCELLED", "Thanh toán thất bại (Saga bù trừ)"
            elif result == "REFUNDED":
                status, reason, refund = "REFUNDED", "Khách hàng hủy đơn", total
            b = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, "wsh-sample-%d" % n)), "booking_code": "MAU-%02d" % n,
                 "user_id": req.body["userIds"][who], "space_id": space["id"], "branch_id": space["branchId"], "start_time": iso(start),
                 "end_time": iso(end), "total_amount": total, "status": status,
                 "qr_token": None if result == "FAILED" else secrets.token_urlsafe(24),
                 "pricing_strategy": price["strategy"], "payment_provider": provider,
                 "refund_pct": 100 if refund else 0, "refund_amount": refund, "cancel_reason": reason,
                 "version": 0, "created_at": iso(created), "services": "[]"}
            try:
                con.execute("INSERT INTO bookings(%s) VALUES(%s)" % (",".join(b), ",".join("?" * len(b))),
                            tuple(b.values()))
            except sqlite3.IntegrityError:
                continue  # da co don mau nay, hoac khung gio da co khach that
            added.append({"branchId": b["branch_id"], "bookingId": b["id"], "userId": b["user_id"], "provider": provider, "amount": total,
                          "refundAmount": refund, "paidAt": iso(created + timedelta(minutes=3)),
                          "status": {"FAILED": "FAILED", "REFUNDED": "REFUNDED"}.get(result, "SUCCEEDED")})
    return added


@app.route("POST", "/internal/reset")
def reset(req):
    with db.tx() as con:
        for table in ("bookings", "maintenance_windows", "outbox_events", "processed_events"):
            con.execute("DELETE FROM " + table)
    return {"ok": True}


# ============================================================ Saga: phan ung su kien
def on_maintenance(con, key, m):
    """Khoa khung gio, huy va hoan 100% cac don bi anh huong. Khach dang ngoi trong phong thi khong dung den."""
    closed = key == "maintenance.closed"
    con.execute("INSERT INTO maintenance_windows VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET active=active AND ?",
                (m["maintenanceId"], m["spaceId"], m["startTime"], m["endTime"], not closed, not closed))
    # phieu dong co the toi truoc phieu lap vi co 3 ban sao cung doc hang doi
    if not con.execute("SELECT active FROM maintenance_windows WHERE id=?", (m["maintenanceId"],)).fetchone()[0]:
        return
    rows = con.execute("SELECT id FROM bookings WHERE space_id=? AND status IN ('PENDING_HOLD','CONFIRMED') "
                       "AND start_time<? AND end_time>?", (m["spaceId"], m["endTime"], m["startTime"])).fetchall()
    for row in rows:
        b = load(con, row["id"])
        state_of(b).cancel_by_host(b, "Phòng bảo trì: " + m["reason"])
        save(con, b)
        con.execute("UPDATE bookings SET maintenance_id=? WHERE id=?", (m["maintenanceId"], b["id"]))
        emit_cancelled(con, b)


def on_event(con, key, data):
    if key.startswith("maintenance."):
        return on_maintenance(con, key, data)
    b = load(con, data["bookingId"])
    if key == "payment.succeeded":
        if b["status"] == "PENDING_HOLD":
            state_of(b).confirm(b)
            save(con, b)
            emit(con, "booking.confirmed", b, qrToken=b["qr_token"], startTime=b["start_time"], endTime=b["end_time"])
        elif b["status"] in ("CANCELLED", "EXPIRED"):  # tien ve sau khi da nha cho: hoan lai 100%
            emit_cancelled(con, b, refund_amount=b["total_amount"])
    elif key == "payment.failed" and b["status"] == "PENDING_HOLD":
        state_of(b).cancel(b, "Thanh toán thất bại (Saga bù trừ)", now())
        save(con, b)
        emit_cancelled(con, b)
    elif key == "payment.refunded" and b["status"] == "CANCELLED":
        state_of(b).refund(b)
        save(con, b)


def sweep():
    """Job nen: BR-02 het han giu cho, BR-05 no-show, tu hoan tat khi het gio."""
    t = now()
    jobs = [("PENDING_HOLD", "created_at", t - HOLD), ("CONFIRMED", "start_time", t - NO_SHOW),
            ("CHECKED_IN", "end_time", t)]
    for status, column, limit in jobs:
        for row in db.query("SELECT id FROM bookings WHERE status=? AND %s<=?" % column, (status, iso(limit))):
            try:
                with db.tx() as con:
                    b = load(con, row["id"])
                    if b["status"] != status:
                        continue  # replica khac da xu ly
                    if status == "CHECKED_IN":
                        state_of(b).complete(b)
                        save(con, b)
                        continue
                    state_of(b).expire(b, "Quá 10 phút chưa thanh toán" if status == "PENDING_HOLD"
                                       else "No-show quá 15 phút")
                    save(con, b)
                    emit_cancelled(con, b)
            except ApiError:
                pass


if __name__ == "__main__":
    start_outbox_relay(db, "booking-service")
    start_consumer(db, "booking.queue", ["payment.*", "maintenance.*"], on_event)
    every(1, sweep)
    app.serve(port_from_argv(3))
