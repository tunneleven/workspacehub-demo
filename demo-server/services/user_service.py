"""User & Auth Service (user_db): FR-01 dang ky/dang nhap/JWT, FR-02 RBAC."""
import hashlib
import hmac
import os
import secrets
import uuid

from common import ANY, ApiError, App, Database, iso, jwt_encode, now, port_from_argv
import time

app = App("user-service")
db = Database("user_db", """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, full_name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'MEMBER', membership_tier TEXT NOT NULL DEFAULT 'STANDARD', created_at TEXT);
CREATE TABLE IF NOT EXISTS refresh_tokens(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL, expires_at INTEGER NOT NULL);
""")
ROLES = ("MEMBER", "SPACE_MANAGER", "ADMIN")
TIERS = ("STANDARD", "GOLD")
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


def view(u):
    return {"id": u["id"], "email": u["email"], "fullName": u["full_name"],
            "role": u["role"], "membershipTier": u["membership_tier"]}


def issue_tokens(u):
    refresh = secrets.token_urlsafe(32)
    with db.tx() as con:
        con.execute("INSERT INTO refresh_tokens VALUES(?,?,?,?)",
                    (str(uuid.uuid4()), u["id"], hashlib.sha256(refresh.encode()).hexdigest(),
                     int(time.time()) + REFRESH_TTL))
    access = jwt_encode({"sub": u["id"], "email": u["email"], "role": u["role"],
                         "tier": u["membership_tier"]}, ACCESS_TTL)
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


@app.route("GET", "/api/v1/users/me", ANY)
def me(req):
    return view(find("id", req.user["sub"]))


@app.route("GET", "/api/v1/users", ("ADMIN",))
def list_users(req):
    return [view(u) for u in db.query("SELECT * FROM users ORDER BY created_at, email")]


@app.route("PATCH", "/api/v1/users/{id}", ("ADMIN",))
def update_user(req, uid):
    u = find("id", uid)
    if not u:
        raise ApiError(404, "Không tìm thấy người dùng.")
    role = req.body.get("role", u["role"])
    tier = req.body.get("membershipTier", u["membership_tier"])
    if role not in ROLES or tier not in TIERS:
        raise ApiError(400, "Role hoặc hạng thành viên không hợp lệ.")
    with db.tx() as con:
        con.execute("UPDATE users SET role=?, membership_tier=? WHERE id=?", (role, tier, uid))
    return view(find("id", uid))


if __name__ == "__main__":
    seed()
    app.serve(port_from_argv(1))
