"""Space Catalog Service (space_db + Redis cache): FR-03 quan ly chi nhanh/khong gian, FR-04 tim kiem.

BUILDER PATTERN: SpaceSearchCriteria.Builder
"""
import sqlite3
import secrets
import uuid

from common import (ApiError, App, CircuitBreaker, Database, call_service, infra, iso,
                    parse_time, port_from_argv, with_retry)

app = App("space-service")
db = Database("space_db", """
CREATE TABLE IF NOT EXISTS branches(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, address TEXT, city TEXT NOT NULL,
  open_time TEXT DEFAULT '07:00', close_time TEXT DEFAULT '22:00', status TEXT DEFAULT 'ACTIVE');
CREATE TABLE IF NOT EXISTS spaces(
  id TEXT PRIMARY KEY, branch_id TEXT NOT NULL REFERENCES branches(id), code TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL, space_type TEXT NOT NULL, capacity INTEGER NOT NULL,
  hourly_rate INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'ACTIVE');
CREATE TABLE IF NOT EXISTS space_amenities(
  space_id TEXT NOT NULL REFERENCES spaces(id), amenity_name TEXT NOT NULL, PRIMARY KEY(space_id, amenity_name));
CREATE TABLE IF NOT EXISTS services(
  code TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, price INTEGER NOT NULL, unit TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'ACTIVE');
""")
TYPES = ("HOT_DESK", "MEETING_ROOM", "PRIVATE_OFFICE")
UNITS = ("BOOKING", "HOUR")  # gia tinh theo don hoac theo gio
# Dich vu cua khong gian: gia 0 la co san, gia > 0 thi khach chon them khi dat.
# space_amenities.amenity_name chinh la services.code.
SERVICES = [("Projector", "Máy chiếu", 0, "BOOKING"), ("Whiteboard", "Bảng trắng", 0, "BOOKING"),
            ("VideoConf", "Họp trực tuyến", 0, "BOOKING"), ("Wifi6", "Wi-Fi 6", 0, "BOOKING"),
            ("Monitor27", "Màn hình 27 inch", 0, "BOOKING"), ("CoffeeBar", "Quầy cà phê", 0, "BOOKING"),
            ("Tea", "Trà và bánh", 80000, "BOOKING"), ("Printing", "In tài liệu, 50 trang", 40000, "BOOKING"),
            ("Technician", "Kỹ thuật viên hỗ trợ", 100000, "HOUR")]
STATUSES = ("ACTIVE", "MAINTENANCE", "INACTIVE")
CACHE_KEY = "cache:spaces:all"
booking_breaker = CircuitBreaker()


# =========================================================== BUILDER PATTERN
class SpaceSearchCriteria:
    """Doi tuong tieu chi bat bien, chi tao duoc qua Builder.build()."""
    __slots__ = ("branch_id", "city", "space_type", "min_capacity", "max_price", "start", "end", "amenities")

    def __init__(self, builder):
        for name in self.__slots__:
            object.__setattr__(self, name, getattr(builder, "_" + name))
        object.__setattr__(self, "amenities", frozenset(self.amenities))

    def __setattr__(self, *_):
        raise AttributeError("SpaceSearchCriteria là bất biến")

    def matches(self, space):
        return (space["status"] == "ACTIVE"
                and (not self.branch_id or space["branchId"] == self.branch_id)
                and (not self.city or space["city"].lower() == self.city.lower())
                and (not self.space_type or space["spaceType"] == self.space_type)
                and space["capacity"] >= self.min_capacity
                and (self.max_price is None or space["hourlyRate"] <= self.max_price)
                and self.amenities <= set(space["amenities"]))

    class Builder:
        def __init__(self):
            self._branch_id = self._city = self._space_type = None
            self._min_capacity, self._max_price = 1, None
            self._start = self._end = None
            self._amenities = set()

        def branch(self, branch_id):
            self._branch_id = branch_id
            return self

        def in_city(self, city):
            self._city = city
            return self

        def type(self, space_type):
            self._space_type = space_type
            return self

        def capacity(self, minimum):
            self._min_capacity = minimum
            return self

        def price_at_most(self, price):
            self._max_price = price
            return self

        def time_range(self, start, end):
            self._start, self._end = start, end
            return self

        def add_amenity(self, name):
            self._amenities.add(name)
            return self

        def build(self):
            if self._space_type and self._space_type not in TYPES:
                raise ApiError(400, "Loại không gian không hợp lệ.")
            if self._start and self._end and self._end <= self._start:
                raise ApiError(400, "endTime phải sau startTime.")
            return SpaceSearchCriteria(self)


# ======================================================================= Du lieu
def seed():
    hn, hp, hcm = ("10000000-0000-0000-0000-00000000000%d" % i for i in (1, 2, 3))
    branches = [(hn, "WorkSpaceHub Hà Nội", "Quận Cầu Giấy", "Hà Nội"),
                (hp, "WorkSpaceHub Hải Phòng", "Quận Lê Chân", "Hải Phòng"),
                (hcm, "WorkSpaceHub TP. Hồ Chí Minh", "Quận 1", "TP. Hồ Chí Minh")]
    spaces = [
        (1, hn, "SP-A1", "Meeting Room A1 (Boardroom)", "MEETING_ROOM", 10, 150000, ["Projector", "Whiteboard", "VideoConf", "Tea", "Technician"]),
        (2, hn, "SP-A2", "Hot Desk Zone B, ghế 12", "HOT_DESK", 1, 45000, ["Wifi6", "Monitor27", "Printing"]),
        (3, hn, "SP-A3", "Meeting Room A3", "MEETING_ROOM", 6, 110000, ["Projector", "Whiteboard", "Tea"]),
        (4, hp, "SP-HP1", "Meeting Room C1 (Lê Chân)", "MEETING_ROOM", 6, 120000, ["Projector", "Whiteboard", "Tea"]),
        (5, hcm, "SP-HCM1", "Private Office Suite 402", "PRIVATE_OFFICE", 8, 220000, ["Wifi6", "Whiteboard", "CoffeeBar", "Printing"]),
    ]
    with db.tx() as con:
        for b in branches:
            con.execute("INSERT OR IGNORE INTO branches(id,name,address,city) VALUES(?,?,?,?)", b)
        for s in SERVICES:
            con.execute("INSERT OR IGNORE INTO services(code,name,price,unit) VALUES(?,?,?,?)", s)
        for n, branch, code, name, kind, cap, rate, amenities in spaces:
            sid = "20000000-0000-0000-0000-00000000000%d" % n
            con.execute("INSERT OR IGNORE INTO spaces VALUES(?,?,?,?,?,?,?,'ACTIVE')",
                        (sid, branch, code, name, kind, cap, rate))
            for a in amenities:
                con.execute("INSERT OR IGNORE INTO space_amenities VALUES(?,?)", (sid, a))


def load_services():
    return [dict(r) for r in db.query("SELECT code, name, price, unit, status FROM services ORDER BY price > 0, rowid")]


def load_spaces():
    active = [s for s in load_services() if s["status"] == "ACTIVE"]
    amenities = {}
    for r in db.query("SELECT * FROM space_amenities ORDER BY amenity_name"):
        amenities.setdefault(r["space_id"], []).append(r["amenity_name"])
    return [{"id": s["id"], "branchId": s["branch_id"], "branchName": s["branch_name"], "city": s["city"],
             "code": s["code"], "name": s["name"], "spaceType": s["space_type"], "capacity": s["capacity"],
             "hourlyRate": s["hourly_rate"], "status": s["status"], "amenities": amenities.get(s["id"], []),
             "services": [v for v in active if v["code"] in amenities.get(s["id"], [])]}
            for s in db.query("SELECT s.*, b.name AS branch_name, b.city FROM spaces s "
                              "JOIN branches b ON b.id=s.branch_id ORDER BY s.code")]


def all_spaces():
    """Cache-aside: doc Redis truoc, truot thi doc DB roi ghi lai (TTL 60 giay)."""
    try:
        cached = infra("POST", "/redis/get", {"key": CACHE_KEY})["value"]
        if cached is not None:
            return cached
        data = load_spaces()
        infra("POST", "/redis/set", {"key": CACHE_KEY, "value": data, "ttl": 60})
        return data
    except OSError:
        return load_spaces()


def evict():
    try:
        infra("POST", "/redis/del", {"key": CACHE_KEY})
    except OSError:
        pass


def busy_space_ids(start, end):
    """Hoi Booking Service. Service do loi thi tra None (khong lam sap luong tim kiem)."""
    try:
        _, data = booking_breaker.run(lambda: with_retry(lambda: call_service(
            "booking-service", "GET", "/internal/bookings/busy?startTime=%s&endTime=%s" % (iso(start), iso(end)))))
        return set(data)
    except (OSError, ApiError):
        return None


# ========================================================================== API
@app.route("GET", "/api/v1/branches")
def branches(req):
    return [{"id": b["id"], "name": b["name"], "address": b["address"], "city": b["city"],
             "openTime": b["open_time"], "closeTime": b["close_time"], "status": b["status"]}
            for b in db.query("SELECT * FROM branches ORDER BY id")]


@app.route("POST", "/api/v1/branches", "branch:manage")
def create_branch(req):
    name, city = req.need("name", "city")
    bid = str(uuid.uuid4())
    with db.tx() as con:
        con.execute("INSERT INTO branches(id,name,address,city,open_time,close_time) VALUES(?,?,?,?,?,?)",
                    (bid, name, req.body.get("address", ""), city,
                     req.body.get("openTime", "07:00"), req.body.get("closeTime", "22:00")))
    return 201, {"id": bid}


@app.route("GET", "/api/v1/spaces")
def list_spaces(req):
    return all_spaces()


@app.route("GET", "/api/v1/spaces/available")
def available(req):
    q = req.query
    try:
        builder = (SpaceSearchCriteria.Builder()
                   .branch(q.get("branchId")).in_city(q.get("city")).type(q.get("type"))
                   .capacity(int(q.get("minCapacity") or 1))
                   .price_at_most(int(q["maxPrice"]) if q.get("maxPrice") else None))
    except ValueError:
        raise ApiError(400, "minCapacity và maxPrice phải là số.")
    if q.get("startTime") and q.get("endTime"):
        builder.time_range(parse_time(q["startTime"], "startTime"), parse_time(q["endTime"], "endTime"))
    for amenity in filter(None, q.get("amenities", "").split(",")):
        builder.add_amenity(amenity.strip())
    criteria = builder.build()

    found = [s for s in all_spaces() if criteria.matches(s)]
    if not criteria.start:
        return [dict(s, available=None) for s in found]
    busy = busy_space_ids(criteria.start, criteria.end)
    if busy is None:  # fallback: van tra danh muc, chua ro con trong hay khong
        return [dict(s, available=None) for s in found]
    return [dict(s, available=True) for s in found if s["id"] not in busy]


@app.route("GET", "/api/v1/spaces/{id}")
def get_space(req, sid):
    for s in all_spaces():
        if s["id"] == sid:
            return s
    raise ApiError(404, "Không tìm thấy không gian.")


def save_space(req, sid, old):
    b = dict(old or {"status": "ACTIVE", "amenities": []}, **req.body)
    try:
        capacity, rate = int(b["capacity"]), int(b["hourlyRate"])
        values = (b["branchId"], b["code"], b["name"], b["spaceType"], capacity, rate, b["status"])
    except (KeyError, TypeError, ValueError):
        raise ApiError(400, "Thiếu hoặc sai branchId, code, name, spaceType, capacity, hourlyRate.")
    if b["spaceType"] not in TYPES or b["status"] not in STATUSES or capacity < 1 or rate <= 0:
        raise ApiError(400, "Loại, trạng thái, sức chứa hoặc đơn giá không hợp lệ.")
    with db.tx() as con:
        if not con.execute("SELECT 1 FROM branches WHERE id=?", (b["branchId"],)).fetchone():
            raise ApiError(400, "Chi nhánh không tồn tại.")
        if con.execute("SELECT 1 FROM spaces WHERE code=? AND id<>?", (b["code"], sid)).fetchone():
            raise ApiError(409, "Mã không gian đã tồn tại.")
        known = {r["code"] for r in con.execute("SELECT code FROM services")}
        if not set(map(str, b["amenities"])) <= known:
            raise ApiError(400, "Có dịch vụ không nằm trong danh mục.")
        con.execute("DELETE FROM space_amenities WHERE space_id=?", (sid,))
        if old:
            con.execute("UPDATE spaces SET branch_id=?,code=?,name=?,space_type=?,capacity=?,hourly_rate=?,"
                        "status=? WHERE id=?", values + (sid,))
        else:
            con.execute("INSERT INTO spaces VALUES(?,?,?,?,?,?,?,?)", (sid,) + values)
        for a in set(b["amenities"]):
            con.execute("INSERT INTO space_amenities VALUES(?,?)", (sid, str(a)))
    evict()
    return next(s for s in load_spaces() if s["id"] == sid)


@app.route("POST", "/api/v1/spaces", "space:manage")
def create_space(req):
    return 201, save_space(req, str(uuid.uuid4()), None)


@app.route("PUT", "/api/v1/spaces/{id}", "space:manage")
def update_space(req, sid):
    old = next((s for s in load_spaces() if s["id"] == sid), None)
    if not old:
        raise ApiError(404, "Không tìm thấy không gian.")
    return save_space(req, sid, old)


@app.route("DELETE", "/api/v1/spaces/{id}", "space:manage")
def deactivate(req, sid):
    """Ngung hoat dong (soft delete) de giu lich su dat cho."""
    with db.tx() as con:
        if not con.execute("UPDATE spaces SET status='INACTIVE' WHERE id=?", (sid,)).rowcount:
            raise ApiError(404, "Không tìm thấy không gian.")
    evict()
    return {"id": sid, "status": "INACTIVE"}



# ================================================================== Dich vu
@app.route("GET", "/api/v1/services")
def list_services(req):
    links = {}
    for r in db.query("SELECT * FROM space_amenities"):
        links.setdefault(r["amenity_name"], []).append(r["space_id"])
    return [dict(s, spaceIds=links.get(s["code"], [])) for s in load_services()]


def save_service(req, old):
    b = dict(old or {"status": "ACTIVE", "unit": "BOOKING"}, **req.body)
    name, price, spaces = str(b.get("name") or "").strip(), b.get("price"), req.body.get("spaceIds")
    if not 1 <= len(name) <= 60:
        raise ApiError(400, "Tên dịch vụ cần từ 1 đến 60 ký tự.")
    if type(price) is not int or not 0 <= price <= 100_000_000:
        raise ApiError(400, "Giá phải là số nguyên, từ 0 trở lên.")
    if b["unit"] not in UNITS or b["status"] not in ("ACTIVE", "INACTIVE"):
        raise ApiError(400, "Cách tính giá hoặc trạng thái không hợp lệ.")
    code = old["code"] if old else "SV-" + secrets.token_hex(4).upper()
    try:
        with db.tx() as con:
            if old:
                con.execute("UPDATE services SET name=?, price=?, unit=?, status=? WHERE code=?",
                            (name, price, b["unit"], b["status"], code))
            else:
                con.execute("INSERT INTO services VALUES(?,?,?,?,?)", (code, name, price, b["unit"], b["status"]))
            if spaces is not None:
                known = {r["id"] for r in con.execute("SELECT id FROM spaces")}
                if not isinstance(spaces, list) or not set(map(str, spaces)) <= known:
                    raise ApiError(400, "Có không gian không tồn tại.")
                con.execute("DELETE FROM space_amenities WHERE amenity_name=?", (code,))
                for sid in set(spaces):
                    con.execute("INSERT INTO space_amenities VALUES(?,?)", (sid, code))
    except sqlite3.IntegrityError:
        raise ApiError(409, "Đã có dịch vụ trùng tên.")
    evict()
    return next(s for s in list_services(req) if s["code"] == code)


def find_service(code):
    found = next((s for s in load_services() if s["code"] == code), None)
    if not found:
        raise ApiError(404, "Không tìm thấy dịch vụ.")
    return found


@app.route("POST", "/api/v1/services", "space:manage")
def create_service(req):
    return 201, save_service(req, None)


@app.route("PUT", "/api/v1/services/{code}", "space:manage")
def update_service(req, code):
    return save_service(req, find_service(code))


@app.route("DELETE", "/api/v1/services/{code}", "space:manage")
def delete_service(req, code):
    """Don da dat giu ban chup ten va gia dich vu nen khong bi anh huong."""
    find_service(code)
    with db.tx() as con:
        con.execute("DELETE FROM space_amenities WHERE amenity_name=?", (code,))
        con.execute("DELETE FROM services WHERE code=?", (code,))
    evict()
    return {"code": code}


if __name__ == "__main__":
    seed()
    app.serve(port_from_argv(2))
