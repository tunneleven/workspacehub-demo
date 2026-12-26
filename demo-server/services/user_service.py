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

from common import (BASE_PERMISSIONS, STAFF_PERMISSIONS, ApiError, App, Database, infra, iso, jwt_encode, now,
                    port_from_argv)

app = App("user-service")
db = Database("user_db", """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, full_name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'MEMBER', membership_tier TEXT NOT NULL DEFAULT 'STANDARD', created_at TEXT);
CREATE TABLE IF NOT EXISTS refresh_tokens(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS roles(code TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS role_permissions(
  role_code TEXT NOT NULL REFERENCES roles(code), permission TEXT NOT NULL, PRIMARY KEY(role_code, permission));
CREATE TABLE IF NOT EXISTS membership_tiers(
  code TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, discount_pct INTEGER NOT NULL, no_peak INTEGER NOT NULL);
""")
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
        ("00000000-0000-0000-0000-000000000004", "admin@wsh.vn", "Quản trị hệ thống", "ADMIN", "STANDARD"),
    ]
    with db.tx() as con:
        for uid, email, name, role, tier in rows:
            con.execute("INSERT OR IGNORE INTO users VALUES(?,?,?,?,?,?,?)",
                        (uid, email, hash_password("Demo@123"), name, role, tier, iso(now())))
        for code, name in (("MEMBER", "Thành viên"), ("SPACE_MANAGER", "Quản lý chi nhánh"),
                           ("ADMIN", "Quản trị viên")):
            con.execute("INSERT OR IGNORE INTO roles VALUES(?,?)", (code, name))
        for p in ("report:view", "booking:all", "payment:all", "notification:all", "space:manage"):
            con.execute("INSERT OR IGNORE INTO role_permissions VALUES('SPACE_MANAGER',?)", (p,))
        con.execute("INSERT OR IGNORE INTO membership_tiers VALUES('STANDARD','Thường',0,0)")
        con.execute("INSERT OR IGNORE INTO membership_tiers VALUES('GOLD','Gold',15,1)")


def all_roles():
    """ADMIN luon co moi quyen, ke ca quyen them sau nay, de khong tu khoa minh khoi he thong."""
    granted = {}
    for r in db.query("SELECT * FROM role_permissions"):
        granted.setdefault(r["role_code"], set()).add(r["permission"])
    return {r["code"]: {"code": r["code"], "name": r["name"], "locked": r["code"] in ("MEMBER", "ADMIN"),
                        "permissions": list(BASE_PERMISSIONS) + [
                            p for p in STAFF_PERMISSIONS if r["code"] == "ADMIN" or p in granted.get(r["code"], ())]}
            for r in db.query("SELECT * FROM roles ORDER BY rowid")}


def all_tiers():
    return {t["code"]: {"code": t["code"], "name": t["name"], "discountPct": t["discount_pct"],
                        "noPeak": bool(t["no_peak"])}
            for t in db.query("SELECT * FROM membership_tiers ORDER BY discount_pct, rowid")}


def claims(u, roles=None, tiers=None):
    """Phan phan quyen va uu dai trong JWT. Hang la uu dai cua khach, chi ap dung cho vai tro MEMBER."""
    role, tiers = (roles or all_roles())[u["role"]], tiers or all_tiers()
    return {"role": role["code"], "roleName": role["name"], "permissions": role["permissions"],
            "membership": tiers[u["membership_tier"] if u["role"] == "MEMBER" else "STANDARD"]}


def view(u, roles=None, tiers=None):
    c = claims(u, roles, tiers)
    return dict(c, id=u["id"], email=u["email"], fullName=u["full_name"], membershipTier=c["membership"]["code"])


def apply_now(where, value):
    """JWT da cap con ghi quyen cu: Gateway doc khoa authz de ap dung ngay. Khoa song bang tuoi JWT."""
    roles, tiers = all_roles(), all_tiers()
    try:
        for u in db.query("SELECT * FROM users WHERE %s=?" % where, (value,)):
            infra("POST", "/redis/set", {"key": "authz:" + u["id"], "value": claims(u, roles, tiers), "ttl": ACCESS_TTL})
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
    email = str(email).strip().lower()
    if "@" not in email or len(str(password)) < 6:
        raise ApiError(400, "Email không hợp lệ hoặc mật khẩu ngắn hơn 6 ký tự.")
    if find("email", email):
        raise ApiError(409, "Email đã được đăng ký.")
    uid = str(uuid.uuid4())
    with db.tx() as con:  # nguoi tu dang ky luon la MEMBER/STANDARD
        con.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?)",
                    (uid, email, hash_password(str(password)), str(name), "MEMBER", "STANDARD", iso(now())))
    return 201, issue_tokens(find("id", uid))


@app.route("POST", "/api/v1/auth/login")
def login(req):
    email, password = req.need("email", "password")
    u = find("email", str(email).strip().lower())
    if not u or not verify_password(str(password), u["password_hash"]):
        raise ApiError(401, "Sai email hoặc mật khẩu.")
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
    return issue_tokens(find("id", row["user_id"]))


@app.route("GET", "/api/v1/users/me", "profile:own")
def me(req):
    return view(find("id", req.user["sub"]))


@app.route("GET", "/api/v1/users", "user:manage")
def list_users(req):
    roles, tiers = all_roles(), all_tiers()
    return [view(u, roles, tiers) for u in db.query("SELECT * FROM users ORDER BY created_at, email")]


@app.route("GET", "/api/v1/users/directory", "booking:all")
def directory(req):
    """Ten khach de nhan vien doi chieu voi don; khong kem vai tro hay hang."""
    return [{"id": u["id"], "fullName": u["full_name"], "email": u["email"]}
            for u in db.query("SELECT id, full_name, email FROM users")]


@app.route("PATCH", "/api/v1/users/{id}", "user:manage|member:manage")
def update_user(req, uid):
    u, roles = find("id", uid), all_roles()
    if not u:
        raise ApiError(404, "Không tìm thấy người dùng.")
    role, tier = req.body.get("role", u["role"]), req.body.get("membershipTier", u["membership_tier"])
    if role not in roles or tier not in all_tiers():
        raise ApiError(400, "Vai trò hoặc hạng thành viên không tồn tại.")
    if "role" in req.body:
        if not req.can("user:manage"):
            raise ApiError(403, "Bạn không có quyền gán vai trò.")
        if uid == req.user["sub"] and role != u["role"]:
            raise ApiError(400, "Không thể tự đổi vai trò của chính mình.")
        must_cover(req, roles[u["role"]]["permissions"])
        must_cover(req, roles[role]["permissions"])
    if "membershipTier" in req.body:
        if not req.can("member:manage"):
            raise ApiError(403, "Bạn không có quyền đổi hạng thành viên.")
        if role != "MEMBER":
            raise ApiError(400, "Hạng thành viên chỉ áp dụng cho tài khoản có vai trò Thành viên.")
    with db.tx() as con:
        con.execute("UPDATE users SET role=?, membership_tier=? WHERE id=?", (role, tier, uid))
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


def write_role(req, code):
    name, wanted = read_name(req), req.body.get("permissions")
    if not isinstance(wanted, list) or not set(map(str, wanted)) <= set(BASE_PERMISSIONS + STAFF_PERMISSIONS):
        raise ApiError(400, "Danh sách quyền không hợp lệ.")
    must_cover(req, wanted)
    try:
        with db.tx() as con:
            if code:
                con.execute("UPDATE roles SET name=? WHERE code=?", (name, code))
                con.execute("DELETE FROM role_permissions WHERE role_code=?", (code,))
            else:
                code = make_code(name)
                con.execute("INSERT INTO roles VALUES(?,?)", (code, name))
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
    editable_role(req, code)
    return write_role(req, code)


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
    roles, tiers = all_roles(), all_tiers()
    return [view(u, roles, tiers) for u in db.query("SELECT * FROM users WHERE role='MEMBER' ORDER BY created_at, email")]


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
            con.execute("INSERT OR IGNORE INTO users VALUES(?,?,?,?,'MEMBER','STANDARD',?)",
                        (uid, email, hash_password(secrets.token_hex(16)), name, iso(now())))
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
