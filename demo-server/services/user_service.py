"""User & Auth Service (user_db): FR-01 dang ky/dang nhap/JWT, FR-02 RBAC, vai tro va hang thanh vien."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
import unicodedata
import uuid

from common import (BASE_PERMISSIONS, GLOBAL_PERMISSIONS, STAFF_PERMISSIONS, ApiError, App, Database, call_service,
                    infra, iso, jwt_encode, now, port_from_argv)

app = App("user-service")
db = Database("user_db", """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, full_name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'MEMBER', membership_tier TEXT NOT NULL DEFAULT 'STANDARD', created_at TEXT,
  status TEXT NOT NULL DEFAULT 'ACTIVE');
CREATE TABLE IF NOT EXISTS user_branches(user_id TEXT NOT NULL, branch_id TEXT NOT NULL, PRIMARY KEY(user_id, branch_id));
CREATE TABLE IF NOT EXISTS refresh_tokens(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS roles(
  code TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, scope TEXT NOT NULL DEFAULT 'BRANCH');
CREATE TABLE IF NOT EXISTS role_permissions(
  role_code TEXT NOT NULL REFERENCES roles(code), permission TEXT NOT NULL, PRIMARY KEY(role_code, permission));
CREATE TABLE IF NOT EXISTS membership_tiers(
  code TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, discount_pct INTEGER NOT NULL, no_peak INTEGER NOT NULL);
""")
ADD_USER = ("INSERT OR IGNORE INTO users(id,email,password_hash,full_name,role,membership_tier,created_at) "
            "VALUES(?,?,?,?,?,?,?)")
ACCESS_TTL, REFRESH_TTL = 2 * 3600, 7 * 86400


# Thu vien chuan Python khong co BCrypt nen ban demo dung PBKDF2; ban Spring Boot dung BCrypt.
def hash_password(password, salt=None):
    salt = salt or os.urandom(16)
    return salt.hex() + ":" + hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 60000).hex()


def verify_password(password, stored):
    return hmac.compare_digest(hash_password(password, bytes.fromhex(stored.split(":")[0])), stored)


def seed():
    rows = [
        ("00000000-0000-0000-0000-000000000001", "member@wsh.vn", "Thành viên thường", "MEMBER", "STANDARD"),
        ("00000000-0000-0000-0000-000000000002", "gold@wsh.vn", "Thành viên Gold", "MEMBER", "GOLD"),
        ("00000000-0000-0000-0000-000000000003", "manager@wsh.vn", "Quản lý chi nhánh", "SPACE_MANAGER", "STANDARD"),
        ("00000000-0000-0000-0000-000000000005", "manager.hcm@wsh.vn", "Quản lý TP. Hồ Chí Minh", "SPACE_MANAGER", "STANDARD"),
        ("00000000-0000-0000-0000-000000000004", "admin@wsh.vn", "Quản trị hệ thống", "ADMIN", "STANDARD"),
    ]
    with db.tx() as con:
        for uid, email, name, role, tier in rows:
            con.execute(ADD_USER, (uid, email, hash_password("Demo@123"), name, role, tier, iso(now())))
        for n, branch in ((3, 1), (5, 3)):  # Ha Noi, TP. Ho Chi Minh
            con.execute("INSERT OR IGNORE INTO user_branches VALUES(?,?)", (
                "00000000-0000-0000-0000-00000000000%d" % n, "10000000-0000-0000-0000-00000000000%d" % branch))
        for code, name in (("MEMBER", "Thành viên"), ("SPACE_MANAGER", "Quản lý chi nhánh"),
                           ("ADMIN", "Quản trị viên")):
            con.execute("INSERT OR IGNORE INTO roles(code,name) VALUES(?,?)", (code, name))
        for p in ("report:view", "booking:all", "payment:all", "notification:all", "space:manage"):
            con.execute("INSERT OR IGNORE INTO role_permissions VALUES('SPACE_MANAGER',?)", (p,))
        con.execute("INSERT OR IGNORE INTO membership_tiers VALUES('STANDARD','Thường',0,0)")
        con.execute("INSERT OR IGNORE INTO membership_tiers VALUES('GOLD','Gold',15,1)")


def all_roles():
    """ADMIN luon co moi quyen, ke ca quyen them sau nay, de khong tu khoa minh khoi he thong."""
    granted = {}
    for r in db.query("SELECT * FROM role_permissions"):
        granted.setdefault(r["role_code"], set()).add(r["permission"])
    roles = {}
    for r in db.query("SELECT * FROM roles ORDER BY rowid"):
        # MEMBER chi co du lieu cua chinh minh nen khong co pham vi
        code, scope = r["code"], {"ADMIN": "ALL", "MEMBER": None}.get(r["code"], r["scope"])
        roles[code] = {"code": code, "name": r["name"], "scope": scope, "locked": code in ("MEMBER", "ADMIN"),
                       "permissions": list(BASE_PERMISSIONS) + [
                           p for p in STAFF_PERMISSIONS if code == "ADMIN" or p in granted.get(code, ())
                           and (scope == "ALL" or p not in GLOBAL_PERMISSIONS)]}
    return roles


def all_assignments():
    found = {}
    for r in db.query("SELECT * FROM user_branches ORDER BY branch_id"):
        found.setdefault(r["user_id"], []).append(r["branch_id"])
    return found


def references():
    """Bang tra cuu dung chung khi dung quyen cho nhieu tai khoan."""
    return all_roles(), all_tiers(), all_assignments()


def all_tiers():
    return {t["code"]: {"code": t["code"], "name": t["name"], "discountPct": t["discount_pct"],
                        "noPeak": bool(t["no_peak"])}
            for t in db.query("SELECT * FROM membership_tiers ORDER BY discount_pct, rowid")}


def claims(u, refs=None):
    """Phan phan quyen va uu dai trong JWT. Hang la uu dai cua khach, chi ap dung cho vai tro MEMBER."""
    roles, tiers, assigned = refs or references()
    role = roles[u["role"]]
    return {"role": role["code"], "roleName": role["name"], "permissions": role["permissions"], "status": u["status"],
            "branches": {"ALL": None, "BRANCH": assigned.get(u["id"], [])}.get(role["scope"], []),
            "membership": tiers[u["membership_tier"] if u["role"] == "MEMBER" else "STANDARD"]}


def view(u, refs=None):
    c = claims(u, refs)
    return dict(c, id=u["id"], email=u["email"], fullName=u["full_name"], membershipTier=c["membership"]["code"])


def apply_now(where, value):
    """JWT da cap con ghi quyen cu: Gateway doc khoa authz de ap dung ngay. Khoa song bang tuoi JWT."""
    refs = references()
    try:
        for u in db.query("SELECT * FROM users WHERE %s=?" % where, (value,)):
            infra("POST", "/redis/set", {"key": "authz:" + u["id"], "value": claims(u, refs), "ttl": ACCESS_TTL})
    except OSError:
        pass  # Redis chet: thay doi co hieu luc khi JWT cu het han


def issue_tokens(u):
    refresh = secrets.token_urlsafe(32)
    with db.tx() as con:
        con.execute("INSERT INTO refresh_tokens VALUES(?,?,?,?)",
                    (str(uuid.uuid4()), u["id"], hashlib.sha256(refresh.encode()).hexdigest(),
                     int(time.time()) + REFRESH_TTL))
    access = jwt_encode(dict(claims(u), sub=u["id"], email=u["email"]), ACCESS_TTL)
    return {"accessToken": access, "refreshToken": refresh, "tokenType": "Bearer", "user": view(u)}


def find(where, value):
    rows = db.query("SELECT * FROM users WHERE %s=?" % where, (value,))
    return rows[0] if rows else None


@app.route("POST", "/api/v1/auth/register")
def register(req):
    email, password, name = req.need("email", "password", "fullName")
    # nguoi tu dang ky luon la MEMBER/STANDARD
    return 201, issue_tokens(add_user(read_email(email), password, str(name), "MEMBER", []))


def read_email(value, uid=None):
    email = str(value).strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        raise ApiError(400, "Email không hợp lệ.")
    other = find("email", email)
    if other and other["id"] != uid:
        raise ApiError(409, "Email đã được đăng ký.")
    return email


def read_password(value):
    if len(str(value)) < 6:
        raise ApiError(400, "Mật khẩu cần ít nhất 6 ký tự.")
    return hash_password(str(value))


def add_user(email, password, name, role, branch_ids):
    uid, hashed = str(uuid.uuid4()), read_password(password)
    with db.tx() as con:
        if not con.execute(ADD_USER, (uid, email, hashed, name, role, "STANDARD", iso(now()))).rowcount:
            raise ApiError(409, "Email đã được đăng ký.")
        for b in branch_ids:
            con.execute("INSERT INTO user_branches VALUES(?,?)", (uid, b))
    return find("id", uid)


@app.route("POST", "/api/v1/auth/login")
def login(req):
    email, password = req.need("email", "password")
    u = find("email", str(email).strip().lower())
    if not u or not verify_password(str(password), u["password_hash"]):
        raise ApiError(401, "Sai email hoặc mật khẩu.")
    if u["status"] == "LOCKED":
        raise ApiError(403, "Tài khoản đã bị khóa. Liên hệ quản trị viên.")
    return issue_tokens(u)


@app.route("POST", "/api/v1/auth/refresh")
def refresh(req):
    token, = req.need("refreshToken")
    digest = hashlib.sha256(str(token).encode()).hexdigest()
    with db.tx() as con:  # moi refresh token chi dung 1 lan
        row = con.execute("SELECT * FROM refresh_tokens WHERE token_hash=?", (digest,)).fetchone()
        con.execute("DELETE FROM refresh_tokens WHERE token_hash=?", (digest,))
    if not row or row["expires_at"] < time.time():
        raise ApiError(401, "Refresh token không hợp lệ hoặc đã hết hạn.")
    u = find("id", row["user_id"])
    if u["status"] == "LOCKED":
        raise ApiError(401, "Tài khoản đã bị khóa.")
    return issue_tokens(u)


@app.route("GET", "/api/v1/users/me", "profile:own")
def me(req):
    return view(find("id", req.user["sub"]))


@app.route("GET", "/api/v1/users", "user:manage")
def list_users(req):
    refs = references()
    return [view(u, refs) for u in db.query("SELECT * FROM users ORDER BY created_at, email")]


@app.route("GET", "/api/v1/users/directory", "booking:all")
def directory(req):
    """Ten khach de nhan vien doi chieu voi don. Nhan vien chi nhanh chi thay khach tung dat o chi nhanh minh."""
    allowed = req.user["branches"]
    if allowed is not None:
        try:
            _, ids = call_service("booking-service", "GET", "/internal/bookings/customers?branchIds=" + ",".join(allowed))
        except OSError:
            raise ApiError(503, "Booking Service tạm thời không phản hồi.")
        known = set(ids) | {req.user["sub"]}
    return [{"id": u["id"], "fullName": u["full_name"], "email": u["email"]}
            for u in db.query("SELECT id, full_name, email FROM users") if allowed is None or u["id"] in known]


def read_branches(ids):
    """Chi nhanh nam o Space Service nen phai hoi, khong doc cheo CSDL."""
    if not isinstance(ids, list) or not ids:
        raise ApiError(400, "Vai trò này quản lý theo chi nhánh, cần chọn ít nhất một chi nhánh.")
    try:
        _, known = call_service("space-service", "GET", "/api/v1/branches")
    except OSError:
        raise ApiError(503, "Chưa kiểm tra được chi nhánh vì Space Service không phản hồi.")
    ids = set(map(str, ids))
    if not ids <= {b["id"] for b in known}:
        raise ApiError(400, "Có chi nhánh không tồn tại.")
    return sorted(ids)


def read_full_name(value):
    name = str(value or "").strip()
    if not 1 <= len(name) <= 80:
        raise ApiError(400, "Họ tên cần từ 1 đến 80 ký tự.")
    return name


@app.route("POST", "/api/v1/users", "user:manage")
def create_user(req):
    email, password, name, code = req.need("email", "password", "fullName", "role")
    role = all_roles().get(code)
    if not role:
        raise ApiError(400, "Vai trò không tồn tại.")
    must_cover(req, role["permissions"])
    branch_ids = read_branches(req.body.get("branchIds")) if role["scope"] == "BRANCH" else []
    return 201, view(add_user(read_email(email), password, read_full_name(name), code, branch_ids))


@app.route("PATCH", "/api/v1/users/{id}", "user:manage|member:manage")
def update_user(req, uid):
    u, roles, b = find("id", uid), all_roles(), req.body
    if not u:
        raise ApiError(404, "Không tìm thấy người dùng.")
    role, tier, status = (b.get("role", u["role"]), b.get("membershipTier", u["membership_tier"]),
                          b.get("status", u["status"]))
    if role not in roles or tier not in all_tiers() or status not in ("ACTIVE", "LOCKED"):
        raise ApiError(400, "Vai trò, hạng thành viên hoặc trạng thái không tồn tại.")
    if set(b) - {"membershipTier"}:
        if not req.can("user:manage"):
            raise ApiError(403, "Bạn không có quyền sửa tài khoản.")
        if uid == req.user["sub"] and (role != u["role"] or status != u["status"]):
            raise ApiError(400, "Không thể tự đổi vai trò hoặc tự khóa tài khoản của chính mình.")
        # dat lai mat khau hay doi email cung la chiem quyen, nen moi thay doi deu phai qua kiem tra nay
        must_cover(req, roles[u["role"]]["permissions"])
        must_cover(req, roles[role]["permissions"])
    if "membershipTier" in b:
        if not req.can("member:manage"):
            raise ApiError(403, "Bạn không có quyền đổi hạng thành viên.")
        if role != "MEMBER":
            raise ApiError(400, "Hạng thành viên chỉ áp dụng cho tài khoản có vai trò Thành viên.")
    by_branch = roles[role]["scope"] == "BRANCH"
    branch_ids = read_branches(b.get("branchIds")) if by_branch and ("branchIds" in b or role != u["role"]) else None
    name = read_full_name(b["fullName"]) if "fullName" in b else u["full_name"]
    email = read_email(b["email"], uid) if "email" in b else u["email"]
    password = read_password(b["password"]) if b.get("password") else u["password_hash"]
    try:
        with db.tx() as con:
            con.execute("UPDATE users SET role=?, membership_tier=?, status=?, full_name=?, email=?, password_hash=? "
                        "WHERE id=?", (role, tier, status, name, email, password, uid))
            if branch_ids is not None or not by_branch:
                con.execute("DELETE FROM user_branches WHERE user_id=?", (uid,))
            for branch in branch_ids or []:
                con.execute("INSERT INTO user_branches VALUES(?,?)", (uid, branch))
            if status == "LOCKED" or password != u["password_hash"]:
                con.execute("DELETE FROM refresh_tokens WHERE user_id=?", (uid,))
    except sqlite3.IntegrityError:
        raise ApiError(409, "Email đã được đăng ký.")
    apply_now("id", uid)
    return view(find("id", uid))


# ==================================================================== Vai tro
def must_cover(req, permissions):
    """Khong ai duoc cap hay sua quyen ma chinh ho khong co."""
    if not set(permissions) <= set(req.user["permissions"]):
        raise ApiError(403, "Vai trò này có quyền mà bạn không có.")


def make_code(name):
    text = unicodedata.normalize("NFD", name.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", "_", text.upper()).strip("_") or "X_" + secrets.token_hex(3).upper()


def read_name(req):
    name = str(req.body.get("name") or "").strip()
    if not 1 <= len(name) <= 40:
        raise ApiError(400, "Tên cần từ 1 đến 40 ký tự.")
    return name


def count_users(column):
    return {r["k"]: r["n"] for r in db.query("SELECT %s AS k, COUNT(*) AS n FROM users %s GROUP BY 1" % (
        column, "WHERE role='MEMBER'" if column == "membership_tier" else ""))}


@app.route("GET", "/api/v1/users/roles", "role:manage|user:manage")
def list_roles(req):
    used = count_users("role")
    return [dict(r, users=used.get(r["code"], 0)) for r in all_roles().values()]


def write_role(req, code, scope="BRANCH"):
    name, wanted, scope = read_name(req), req.body.get("permissions"), req.body.get("scope", scope)
    if scope not in ("ALL", "BRANCH"):
        raise ApiError(400, "Phạm vi dữ liệu không hợp lệ.")
    if not isinstance(wanted, list) or not set(map(str, wanted)) <= set(BASE_PERMISSIONS + STAFF_PERMISSIONS):
        raise ApiError(400, "Danh sách quyền không hợp lệ.")
    if scope == "BRANCH" and set(wanted) & set(GLOBAL_PERMISSIONS):
        raise ApiError(400, "Quyền quản lý chi nhánh, hội viên, tài khoản và vai trò chỉ dành cho phạm vi toàn hệ thống.")
    must_cover(req, wanted)
    try:
        with db.tx() as con:
            if code:
                con.execute("UPDATE roles SET name=?, scope=? WHERE code=?", (name, scope, code))
                con.execute("DELETE FROM role_permissions WHERE role_code=?", (code,))
            else:
                code = make_code(name)
                con.execute("INSERT INTO roles VALUES(?,?,?)", (code, name, scope))
            for p in set(wanted) & set(STAFF_PERMISSIONS):
                con.execute("INSERT INTO role_permissions VALUES(?,?)", (code, p))
    except sqlite3.IntegrityError:
        raise ApiError(409, "Đã có vai trò trùng tên.")
    apply_now("role", code)
    return all_roles()[code]


def editable_role(req, code):
    role = all_roles().get(code)
    if not role:
        raise ApiError(404, "Không tìm thấy vai trò.")
    if role["locked"]:
        raise ApiError(400, "Vai trò %s là vai trò gốc, không sửa hay xóa được." % role["name"])
    if code == req.user["role"]:
        raise ApiError(400, "Không thể sửa vai trò bạn đang giữ.")
    must_cover(req, role["permissions"])
    return role


@app.route("POST", "/api/v1/users/roles", "role:manage")
def create_role(req):
    return 201, write_role(req, None)


@app.route("PUT", "/api/v1/users/roles/{code}", "role:manage")
def update_role(req, code):
    return write_role(req, code, editable_role(req, code)["scope"])


@app.route("DELETE", "/api/v1/users/roles/{code}", "role:manage")
def delete_role(req, code):
    editable_role(req, code)
    with db.tx() as con:
        n = con.execute("SELECT COUNT(*) FROM users WHERE role=?", (code,)).fetchone()[0]
        if n:
            raise ApiError(409, "Còn %d tài khoản đang giữ vai trò này. Chuyển họ sang vai trò khác trước." % n)
        con.execute("DELETE FROM role_permissions WHERE role_code=?", (code,))
        con.execute("DELETE FROM roles WHERE code=?", (code,))
    return {"code": code}


# =========================================================== Hang thanh vien
@app.route("GET", "/api/v1/users/members", "member:manage")
def list_members(req):
    refs = references()
    return [view(u, refs) for u in db.query("SELECT * FROM users WHERE role='MEMBER' ORDER BY created_at, email")]


@app.route("GET", "/api/v1/users/tiers", "member:manage")
def list_tiers(req):
    used = count_users("membership_tier")
    return [dict(t, locked=t["code"] == "STANDARD", members=used.get(t["code"], 0)) for t in all_tiers().values()]


def write_tier(req, code):
    name, pct, no_peak = read_name(req), req.body.get("discountPct"), req.body.get("noPeak") is True
    if type(pct) is not int or not 0 <= pct <= 90:
        raise ApiError(400, "Mức giảm giá là số nguyên từ 0 đến 90.")
    try:
        with db.tx() as con:
            if code:
                con.execute("UPDATE membership_tiers SET name=?, discount_pct=?, no_peak=? WHERE code=?",
                            (name, pct, no_peak, code))
            else:
                code = make_code(name)
                con.execute("INSERT INTO membership_tiers VALUES(?,?,?,?)", (code, name, pct, no_peak))
    except sqlite3.IntegrityError:
        raise ApiError(409, "Đã có hạng trùng tên.")
    apply_now("membership_tier", code)
    return all_tiers()[code]


def editable_tier(code):
    if code not in all_tiers():
        raise ApiError(404, "Không tìm thấy hạng.")
    if code == "STANDARD":
        raise ApiError(400, "Hạng mặc định không sửa hay xóa được.")


@app.route("POST", "/api/v1/users/tiers", "member:manage")
def create_tier(req):
    return 201, write_tier(req, None)


@app.route("PUT", "/api/v1/users/tiers/{code}", "member:manage")
def update_tier(req, code):
    editable_tier(code)
    return write_tier(req, code)


@app.route("DELETE", "/api/v1/users/tiers/{code}", "member:manage")
def delete_tier(req, code):
    editable_tier(code)
    with db.tx() as con:
        n = con.execute("SELECT COUNT(*) FROM users WHERE membership_tier=? AND role='MEMBER'", (code,)).fetchone()[0]
        if n:
            raise ApiError(409, "Còn %d hội viên thuộc hạng này. Chuyển họ sang hạng khác trước." % n)
        con.execute("UPDATE users SET membership_tier='STANDARD' WHERE membership_tier=?", (code,))
        con.execute("DELETE FROM membership_tiers WHERE code=?", (code,))
    return {"code": code}


# ================================================================== Du lieu mau
SAMPLE_USERS = [("00000000-0000-0000-0000-00000000009%d" % i, "khach%d.mau@wsh.vn" % i, name + " (mẫu)")
                for i, name in enumerate(("Nguyễn Minh An", "Trần Thu Hà", "Phạm Quốc Bảo", "Lê Ngọc Mai"), 1)]


@app.route("POST", "/internal/sample")
def add_samples(req):
    """Khach cho don mau; mat khau ngau nhien nen khong dang nhap duoc."""
    with db.tx() as con:
        for uid, email, name in SAMPLE_USERS:
            con.execute(ADD_USER, (uid, email, hash_password(secrets.token_hex(16)), name, "MEMBER", "STANDARD",
                                   iso(now())))
    return [u[0] for u in SAMPLE_USERS]


@app.route("POST", "/internal/reset")
def reset(req):
    with db.tx() as con:
        for uid, _, _ in SAMPLE_USERS:
            con.execute("DELETE FROM users WHERE id=?", (uid,))
    return {"ok": True}


if __name__ == "__main__":
    seed()
    app.serve(port_from_argv(1))
