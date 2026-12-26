"""Kiem thu dau cuoi: tu bat server o port rieng roi goi API that.

    python3 demo-server/test_demo.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("TEST_PORT", "18080"))
os.environ.update(PORT=str(PORT), WSH_DATA_DIR=tempfile.mkdtemp(prefix="wsh-test-"))
sys.path.insert(0, os.path.join(ROOT, "services"))
from common import call  # noqa: E402

VN = timezone(timedelta(hours=7))
A1 = "20000000-0000-0000-0000-000000000001"
A2 = "20000000-0000-0000-0000-000000000002"


def weekday(ahead=2):
    d = datetime.now(VN).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=ahead)
    while d.weekday() > 4:
        d += timedelta(days=1)
    return d


def slot(h1, h2, day=None):
    day = day or weekday()
    return {"startTime": (day + timedelta(hours=h1)).isoformat(), "endTime": (day + timedelta(hours=h2)).isoformat()}

HN, HCM = ("10000000-0000-0000-0000-00000000000%d" % n for n in (1, 3))


class DemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")])
        for _ in range(150):
            try:
                services = call(PORT, "GET", "/api/v1/system/services")[1]
                if all(s["status"] == "UP" for s in services) and len(services[2]["instances"]) == 3:
                    break
            except OSError:
                pass
            time.sleep(0.2)
        else:
            cls.proc.terminate()  # setUpClass loi thi tearDownClass khong chay
            raise RuntimeError("Server không khởi động được")
        cls.tokens = {}
        for name in ("member", "gold", "manager", "manager.hcm", "admin"):
            _, r = call(PORT, "POST", "/api/v1/auth/login", {"email": name + "@wsh.vn", "password": "Demo@123"})
            cls.tokens[name] = r["accessToken"]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(10)

    def setUp(self):
        self.api("POST", "/api/v1/demo/reset")

    def api(self, method, path, body=None, who=None):
        headers = {"Authorization": "Bearer " + self.tokens[who]} if who else {}
        return call(PORT, method, path, body, headers, timeout=30)

    def book(self, who="member", space=A1, times=None, **extra):
        return self.api("POST", "/api/v1/bookings", dict(spaceId=space, **(times or slot(9, 11)), **extra), who)

    def until(self, fn, message, seconds=12):
        end = time.time() + seconds
        while time.time() < end:
            value = fn()
            if value:
                return value
            time.sleep(0.1)
        self.fail(message)

    def wait_status(self, booking_id, status):
        return self.until(lambda: (lambda b: b if b["status"] == status else None)(
            self.api("GET", "/api/v1/bookings/" + booking_id, who="admin")[1]), "Đơn không chuyển sang " + status)

    def pay(self, booking_id, success=True, who="member"):
        def attempt():
            status, data = self.api("POST", "/api/v1/payments/sandbox/" + booking_id, {"success": success}, who)
            return data if status == 200 else None
        return self.until(attempt, "Không thanh toán được")

    def confirmed(self, **kw):
        status, b = self.book(**kw)
        self.assertEqual(201, status, b)
        self.pay(b["id"])
        return self.wait_status(b["id"], "CONFIRMED")

    def clock(self, **body):
        self.assertEqual(200, self.api("POST", "/api/v1/demo/clock", body)[0])

    # ------------------------------------------------------ 6 test case cua bao cao
    def test_tc01_search(self):
        times = slot(9, 11)
        q = "/api/v1/spaces/available?city=H%C3%A0%20N%E1%BB%99i&type=MEETING_ROOM&minCapacity=6&startTime={}&endTime={}".format(
            times["startTime"].replace("+", "%2B"), times["endTime"].replace("+", "%2B"))
        self.assertEqual(["SP-A1", "SP-A3"], [s["code"] for s in self.api("GET", q)[1]])
        self.book()
        self.assertEqual(["SP-A3"], [s["code"] for s in self.api("GET", q)[1]])

    def test_tc02_pricing(self):
        def total(who, times, promo=""):
            return self.api("GET", "/api/v1/bookings/quote?spaceId=%s&startTime=%s&endTime=%s&promoCode=%s" % (
                A1, times["startTime"].replace("+", "%2B"), times["endTime"].replace("+", "%2B"), promo), who=who)[1]
        self.assertEqual(360000, total("member", slot(9, 11))["totalAmount"])
        gold = total("gold", slot(9, 11))
        self.assertEqual((255000, "GoldMemberPricingStrategy"), (gold["totalAmount"], gold["strategy"]))
        self.assertEqual(300000, total("member", slot(18, 20))["totalAmount"])
        self.assertEqual(270000, total("member", slot(18, 20), "WELCOME10")["totalAmount"])

    def test_tc03_concurrency(self):
        for _ in range(5):
            self.api("POST", "/api/v1/demo/reset")
            time.sleep(0.5)
            r = self.api("POST", "/api/v1/demo/stress-test", dict(spaceId=A1, threads=50, **slot(9, 11)), "member")[1]
            self.assertEqual((1, 49, 0), (r["created"], r["conflict"], r["other"]), r)

    def test_tc04_saga_compensation(self):
        _, b = self.book()
        self.pay(b["id"], success=False)
        self.wait_status(b["id"], "CANCELLED")
        self.assertEqual(201, self.book()[0])

    def test_tc05_refund_50(self):
        b = self.confirmed()
        start = datetime.fromisoformat(b["startTime"].replace("Z", "+00:00"))
        self.clock(at=(start - timedelta(hours=5)).isoformat())
        status, c = self.api("POST", "/api/v1/bookings/%s/cancel" % b["id"], {}, "member")
        self.assertEqual((200, 50, 180000), (status, c["refundPct"], c["refundAmount"]))
        self.wait_status(b["id"], "REFUNDED")
        p = self.api("GET", "/api/v1/payments/checkout/" + b["id"], who="member")[1]
        self.assertEqual(("REFUNDED", 180000), (p["status"], p["refundAmount"]))

    def test_tc06_state_blocks_checkin(self):
        _, b = self.book()
        status, r = self.api("POST", "/api/v1/bookings/%s/checkin" % b["id"], {"qrToken": "x"}, "member")
        self.assertEqual(400, status)
        self.assertIn("chưa thanh toán", r["error"])

    # ------------------------------------------------------------- Quy tac khac
    def test_partial_overlap_is_blocked(self):
        self.assertEqual(201, self.book(times=slot(9, 11))[0])
        status, r = self.book(times=slot(10, 12))
        self.assertEqual((409, "DB_EXCLUSION"), (status, r["blockedBy"]))
        self.assertEqual(201, self.book(times=slot(11, 12))[0])

    def test_slot_rules(self):
        self.assertEqual(400, self.book(times=slot(9, 9.25))[0])
        self.assertEqual(400, self.book(times=slot(7, 20))[0])
        self.assertEqual(400, self.book(times=slot(9, 11, weekday() - timedelta(days=30)))[0])

    def test_hold_expires_after_10_minutes(self):
        _, b = self.book()
        self.clock(addSeconds=601)
        self.wait_status(b["id"], "EXPIRED")
        self.assertEqual(201, self.book()[0])

    def test_checkin_window_then_complete(self):
        b = self.confirmed()
        url, body = "/api/v1/bookings/%s/checkin" % b["id"], {"qrToken": b["qrToken"]}
        self.assertEqual(400, self.api("POST", url, body, "member")[0])  # con qua som
        start = datetime.fromisoformat(b["startTime"].replace("Z", "+00:00"))
        self.clock(at=(start - timedelta(minutes=10)).isoformat())
        self.until(lambda: any(n["event"] == "booking.reminder" for n in
                               self.api("GET", "/api/v1/notifications", who="member")[1]), "Không có nhắc lịch")
        self.assertEqual(400, self.api("POST", url, {"qrToken": "sai"}, "member")[0])
        self.assertEqual("CHECKED_IN", self.api("POST", url, body, "member")[1]["status"])
        self.clock(addSeconds=3 * 3600)
        self.wait_status(b["id"], "COMPLETED")
        report = self.api("GET", "/api/v1/reports/occupancy", who="manager")
        self.assertEqual(200, report[0])

    def test_no_show(self):
        b = self.confirmed()
        start = datetime.fromisoformat(b["startTime"].replace("Z", "+00:00"))
        self.clock(at=(start + timedelta(minutes=16)).isoformat())
        self.wait_status(b["id"], "EXPIRED")

    def test_late_payment_is_refunded(self):
        _, b = self.book()
        self.clock(addSeconds=601)
        self.wait_status(b["id"], "EXPIRED")
        self.until(lambda: self.api("GET", "/api/v1/payments/checkout/" + b["id"], who="member")[1].get("status")
                   == "CANCELLED", "Giao dịch chưa bị hủy")
        self.assertEqual(("REFUNDED", 360000), (lambda p: (p["status"], p["refundAmount"]))(self.pay(b["id"])))

    def test_rbac_and_ownership(self):
        self.assertEqual(401, self.api("GET", "/api/v1/bookings")[0])
        self.assertEqual(403, self.api("GET", "/api/v1/users", who="member")[0])
        self.assertEqual(403, self.api("GET", "/api/v1/reports/occupancy", who="gold")[0])
        self.assertEqual(200, self.api("GET", "/api/v1/users", who="admin")[0])
        _, b = self.book("member")
        self.assertEqual(403, self.api("POST", "/api/v1/bookings/%s/cancel" % b["id"], {}, "gold")[0])
        self.assertEqual(403, self.api("POST", "/api/v1/payments/sandbox/" + b["id"], {}, "gold")[0]
                         if self.until(lambda: self.api("GET", "/api/v1/payments/checkout/" + b["id"],
                                                        who="member")[0] == 200, "Chưa có giao dịch") else None)

    def test_assign_role(self):
        email = "staff%d@wsh.vn" % time.time_ns()
        _, r = call(PORT, "POST", "/api/v1/auth/register", {"email": email, "password": "secret1", "fullName": "S"})
        uid, old = r["user"]["id"], {"Authorization": "Bearer " + r["accessToken"]}
        self.assertEqual(403, call(PORT, "GET", "/api/v1/reports/occupancy", None, old)[0])
        change = {"role": "SPACE_MANAGER", "branchIds": [HN]}
        self.assertEqual(403, self.api("PATCH", "/api/v1/users/" + uid, change, "manager")[0])
        self.assertEqual(200, self.api("PATCH", "/api/v1/users/" + uid, change, "admin")[0])
        self.assertEqual(200, call(PORT, "GET", "/api/v1/reports/occupancy", None, old)[0])  # JWT cu, quyen moi
        self.api("PATCH", "/api/v1/users/" + uid, {"role": "MEMBER"}, "admin")
        self.api("POST", "/api/v1/demo/reset")
        self.assertEqual(403, call(PORT, "GET", "/api/v1/reports/occupancy", None, old)[0])  # thu hoi ngay
        self.api("PATCH", "/api/v1/users/" + uid, {"membershipTier": "GOLD"}, "admin")
        _, r = self.api("PATCH", "/api/v1/users/" + uid, change, "admin")
        self.assertEqual("STANDARD", r["membershipTier"])  # Gold la hang cua khach, khong theo sang vai tro khac
        self.assertEqual(400, self.api("PATCH", "/api/v1/users/" + uid, {"membershipTier": "GOLD"}, "admin")[0])
        _, r = call(PORT, "POST", "/api/v1/auth/login", {"email": email, "password": "secret1"})
        new = {"Authorization": "Bearer " + r["accessToken"]}
        self.assertEqual(200, call(PORT, "GET", "/api/v1/reports/occupancy", None, new)[0])
        self.assertEqual(403, call(PORT, "GET", "/api/v1/users", None, new)[0])
        _, me = self.api("GET", "/api/v1/users/me", who="admin")
        self.assertEqual(400, self.api("PATCH", "/api/v1/users/" + me["id"], {"role": "MEMBER"}, "admin")[0])

    def new_user(self):
        email = "u%d@wsh.vn" % time.time_ns()
        _, r = call(PORT, "POST", "/api/v1/auth/register", {"email": email, "password": "secret1", "fullName": "U"})
        return r["user"]["id"], {"Authorization": "Bearer " + r["accessToken"]}

    def test_maintenance_saga(self):
        paid = self.confirmed()  # 09:00-11:00
        _, hold = self.book("gold", times=slot(13, 14))
        _, other = self.book("gold", times=slot(18, 19))
        path, t = "/api/v1/maintenances", slot(10, 15)
        body = dict(t, spaceId=A1, reason="Sửa điều hòa")
        self.assertEqual(403, self.api("POST", path, body, "member")[0])
        self.assertEqual(409, self.api("PUT", "/api/v1/spaces/" + A1, {"status": "INACTIVE"}, "manager")[0])
        _, hit = self.api("GET", "/api/v1/bookings/impact?" + urlencode(dict(t, spaceId=A1)), who="manager")
        self.assertEqual({paid["id"], hold["id"]}, {b["id"] for b in hit})
        status, m = self.api("POST", path, body, "manager")
        self.assertEqual((201, "SCHEDULED"), (status, m["status"]))
        self.assertEqual(409, self.api("POST", path, body, "manager")[0])
        get = lambda b: self.api("GET", "/api/v1/bookings/" + b["id"], who="admin")[1]
        self.until(lambda: get(paid)["status"] == "REFUNDED" and get(hold)["status"] == "CANCELLED",
                   "Đơn bị ảnh hưởng chưa được hủy và hoàn tiền")
        b = get(paid)
        self.assertEqual((100, paid["totalAmount"], m["id"]), (b["refundPct"], b["refundAmount"], b["maintenanceId"]))
        self.assertEqual("PENDING_HOLD", get(other)["status"])
        self.until(lambda: any("Sửa điều hòa" in n["message"] for n in
                               self.api("GET", "/api/v1/notifications", who="member")[1]), "Khách chưa được báo")
        status, r = self.book(times=slot(11, 12))
        self.assertEqual((409, "MAINTENANCE"), (status, r["blockedBy"]))
        free = lambda: A1 in {s["id"] for s in self.api("GET", "/api/v1/spaces/available?" + urlencode(slot(11, 12)))[1]}
        self.assertFalse(free())
        self.assertEqual("CANCELLED", self.api("POST", path + "/%s/close" % m["id"], {}, "manager")[1]["status"])
        self.until(free, "Phòng chưa mở lại")
        self.assertEqual(201, self.book(times=slot(11, 12))[0])

    def test_maintenance_while_in_use_and_booking_down(self):
        b = self.confirmed(space=A2)
        start = datetime.fromisoformat(b["startTime"].replace("Z", "+00:00"))
        self.api("POST", "/api/v1/demo/clock", {"at": start.isoformat()})
        self.assertEqual(200, self.api("POST", "/api/v1/bookings/%s/checkin" % b["id"], {"qrToken": b["qrToken"]}, "member")[0])
        body = dict(slot(9, 12, start.astimezone(VN).replace(hour=0)), spaceId=A2, reason="Thay bàn")
        self.assertEqual(409, self.api("POST", "/api/v1/maintenances", body, "manager")[0])
        self.api("POST", "/api/v1/demo/reset")
        _, hold = self.book(space=A2)
        self.api("POST", "/api/v1/demo/services/booking-service/stop")
        try:
            self.assertEqual(201, self.api("POST", "/api/v1/maintenances", dict(slot(9, 11), spaceId=A2, reason="Thay bàn"), "manager")[0])
        finally:
            self.api("POST", "/api/v1/demo/services/booking-service/start")

        def done():
            status, r = self.api("GET", "/api/v1/bookings/" + hold["id"], who="member")
            return status == 200 and r["status"] == "CANCELLED"
        self.until(done, "Booking khởi động lại mà không xử lý bù phiếu bảo trì", 25)

    def test_space_services(self):
        path, t = "/api/v1/services", slot(9, 11)
        body = {"name": "Dịch vụ %d" % time.time_ns(), "price": 50000, "unit": "HOUR", "spaceIds": [A1]}
        self.assertEqual(403, self.api("POST", path, body, "member")[0])
        self.assertEqual(403, self.api("POST", path, body, "manager")[0])  # danh muc dung chung moi chi nhanh
        self.assertEqual(400, self.api("POST", path, dict(body, price=-1), "admin")[0])
        status, s = self.api("POST", path, body, "admin")
        self.assertEqual((201, [A1]), (status, s["spaceIds"]))
        self.assertEqual(409, self.api("POST", path, body, "admin")[0])
        # 360.000 tien phong gio cao diem, WELCOME10 chi giam tien phong, dich vu 50.000 x 2 gio
        query = urlencode({"spaceId": A1, **t, "promoCode": "WELCOME10", "services": s["code"]})
        _, q = self.api("GET", "/api/v1/bookings/quote?" + query, who="member")
        self.assertEqual((36000, 100000, 424000), (q["promoDiscount"], q["servicesAmount"], q["totalAmount"]))
        self.assertEqual(400, self.book(space=A2, services=[s["code"]])[0])
        self.assertEqual(400, self.book(services=["Projector"])[0])  # co san, khong tinh phi
        status, b = self.book(services=[s["code"]])
        self.assertEqual((201, 460000), (status, b["totalAmount"]))
        # doi gia roi xoa: don da dat giu nguyen
        self.assertEqual(200, self.api("PUT", path + "/" + s["code"], {"price": 90000}, "admin")[0])
        self.assertEqual(200, self.api("DELETE", path + "/" + s["code"], who="admin")[0])
        _, b = self.api("GET", "/api/v1/bookings/" + b["id"], who="member")
        self.assertEqual((460000, 100000), (b["totalAmount"], b["services"][0]["amount"]))
        self.assertEqual(400, self.book("gold", times=slot(14, 16), services=[s["code"]])[0])

    def test_branch_scope(self):
        far = next(s for s in self.api("GET", "/api/v1/spaces")[1] if s["branchId"] == HCM)
        near, away = self.confirmed(), self.book("gold", space=far["id"])[1]
        self.until(lambda: self.api("GET", "/api/v1/payments/checkout/" + away["id"], who="gold")[0] == 200, "Chưa có giao dịch")
        ids = lambda path, key, who: {x[key] for x in self.api("GET", path, who=who)[1]}
        for who, mine, other in (("manager", near, away), ("manager.hcm", away, near)):
            self.assertEqual({mine["id"]}, ids("/api/v1/bookings", "id", who))
            self.assertEqual({mine["id"]}, ids("/api/v1/payments", "bookingId", who))
            self.assertNotIn(other["id"], ids("/api/v1/notifications", "bookingId", who))
            self.assertEqual(403, self.api("GET", "/api/v1/bookings/" + other["id"], who=who)[0])
            self.assertEqual(403, self.api("GET", "/api/v1/payments/checkout/" + other["id"], who=who)[0])
            self.assertEqual(403, self.api("POST", "/api/v1/bookings/%s/cancel" % other["id"], {}, who)[0])
            people = ids("/api/v1/users/directory", "id", who)
            self.assertIn(mine["userId"], people)
            self.assertNotIn(other["userId"], people)
            self.assertEqual(1, len(ids("/api/v1/reports/occupancy", "branchName", who)))
        self.assertIn(near["id"], ids("/api/v1/notifications", "bookingId", "manager"))
        self.assertEqual({near["id"], away["id"]}, ids("/api/v1/bookings", "id", "admin"))
        self.assertEqual({HN, HCM}, ids("/api/v1/payments", "branchId", "admin"))
        # ghi: khong sua phong chi nhanh khac, khong day phong sang chi nhanh khac
        plan = dict(slot(18, 19), spaceId=far["id"], reason="X")
        self.assertEqual(403, self.api("PUT", "/api/v1/spaces/" + far["id"], {"hourlyRate": 1000}, "manager")[0])
        self.assertEqual(403, self.api("DELETE", "/api/v1/spaces/" + far["id"], who="manager")[0])
        self.assertEqual(403, self.api("PUT", "/api/v1/spaces/" + A2, {"branchId": HCM}, "manager")[0])
        self.assertEqual(409, self.api("PUT", "/api/v1/spaces/" + A1, {"branchId": HCM}, "admin")[0])  # con don
        self.assertEqual(403, self.api("POST", "/api/v1/maintenances", plan, "manager")[0])
        self.assertEqual(403, self.api("GET", "/api/v1/bookings/impact?" + urlencode(plan), who="manager")[0])
        status, m = self.api("POST", "/api/v1/maintenances", plan, "manager.hcm")
        self.assertEqual(201, status)
        self.assertEqual(403, self.api("POST", "/api/v1/maintenances/%s/close" % m["id"], {}, "manager")[0])
        self.assertEqual([], self.api("GET", "/api/v1/maintenances", who="manager")[1])

    def test_manage_users(self):
        path, email = "/api/v1/users", "nv%d@wsh.vn" % time.time_ns()
        body = {"email": email, "password": "secret1", "fullName": "Nhân viên", "role": "SPACE_MANAGER", "branchIds": [HN]}
        login = lambda e, p: call(PORT, "POST", "/api/v1/auth/login", {"email": e, "password": p})
        self.assertEqual(403, self.api("POST", path, body, "manager")[0])
        for bad in ({"branchIds": []}, {"branchIds": ["x"]}, {"password": "123"}, {"email": "abc"}, {"role": "X"}):
            self.assertEqual(400, self.api("POST", path, dict(body, **bad), "admin")[0], bad)
        status, u = self.api("POST", path, body, "admin")
        self.assertEqual((201, [HN]), (status, u["branches"]))
        self.assertEqual(409, self.api("POST", path, body, "admin")[0])
        _, r = login(email, "secret1")
        h, one = {"Authorization": "Bearer " + r["accessToken"]}, path + "/" + u["id"]
        me = lambda: call(PORT, "GET", path + "/me", None, h)
        cities = lambda: {x["branchName"] for x in call(PORT, "GET", "/api/v1/reports/occupancy", None, h)[1]}
        before = cities()
        self.api("PATCH", one, {"branchIds": [HCM], "fullName": "Tên mới"}, "admin")  # JWT cu, pham vi moi
        self.assertEqual("Tên mới", me()[1]["fullName"])
        self.assertTrue(before.isdisjoint(cities()))
        after = cities()
        self.api("PATCH", one, {"branchIds": [HN, HCM]}, "admin")  # mot nguoi quan ly nhieu chi nhanh
        self.assertEqual(before | after, cities())
        self.assertEqual(200, self.api("PATCH", one, {"password": "secret2"}, "admin")[0])
        self.assertEqual((401, 200), (login(email, "secret1")[0], login(email, "secret2")[0]))
        self.assertEqual(401, call(PORT, "POST", "/api/v1/auth/refresh", {"refreshToken": r["refreshToken"]})[0])
        self.assertEqual(200, self.api("PATCH", one, {"status": "LOCKED"}, "admin")[0])
        self.assertEqual((401, 403), (me()[0], login(email, "secret2")[0]))
        self.api("PATCH", one, {"status": "ACTIVE"}, "admin")
        self.assertEqual(200, me()[0])
        admin = path + "/" + self.api("GET", path + "/me", who="admin")[1]["id"]
        self.assertEqual(400, self.api("PATCH", admin, {"status": "LOCKED"}, "admin")[0])
        # nguoi co quyen quan ly tai khoan khong dat lai duoc mat khau cua vai tro manh hon
        roles = path + "/roles"
        self.assertEqual(400, self.api("POST", roles, {"name": "Nhân sự", "permissions": ["user:manage"]}, "admin")[0])
        self.assertEqual(201, self.api("POST", roles, {"name": "Nhân sự", "permissions": ["user:manage"], "scope": "ALL"}, "admin")[0])
        self.assertEqual(200, self.api("PATCH", one, {"role": "NHAN_SU"}, "admin")[0])
        self.assertEqual(403, call(PORT, "PATCH", admin, {"password": "hacked1"}, h)[0])
        self.api("PATCH", one, {"role": "MEMBER"}, "admin")
        self.assertEqual(200, self.api("DELETE", roles + "/NHAN_SU", who="admin")[0])

    def test_custom_role(self):
        uid, h = self.new_user()
        roles = "/api/v1/users/roles"
        self.assertEqual(403, self.api("POST", roles, {"name": "X", "permissions": []}, "manager")[0])
        status, role = self.api("POST", roles, {"name": "Lễ tân", "permissions": ["booking:all"]}, "admin")
        self.assertEqual((201, "LE_TAN"), (status, role["code"]))
        self.assertEqual(409, self.api("POST", roles, {"name": "Lễ tân", "permissions": []}, "admin")[0])
        self.assertEqual(400, self.api("POST", roles, {"name": "Y", "permissions": ["root"]}, "admin")[0])
        self.assertEqual(200, self.api("PATCH", "/api/v1/users/" + uid, {"role": "LE_TAN", "branchIds": [HN]}, "admin")[0])
        see = lambda path: call(PORT, "GET", path, None, h)[0]
        self.assertEqual((200, 403), (see("/api/v1/users/directory"), see("/api/v1/payments")))
        # sua quyen cua vai tro: nguoi dang giu vai tro do nhan ngay
        self.api("PUT", roles + "/LE_TAN", {"name": "Lễ tân", "permissions": ["payment:all", "user:manage"], "scope": "ALL"}, "admin")
        self.assertEqual((403, 200), (see("/api/v1/users/directory"), see("/api/v1/payments")))
        # co quyen gan vai tro nhung khong duoc gan vai tro manh hon minh
        other, _ = self.new_user()
        self.assertEqual(403, call(PORT, "PATCH", "/api/v1/users/" + other, {"role": "ADMIN"}, h)[0])
        self.assertEqual(409, self.api("DELETE", roles + "/LE_TAN", who="admin")[0])
        self.assertEqual(400, self.api("DELETE", roles + "/ADMIN", who="admin")[0])
        self.api("PATCH", "/api/v1/users/" + uid, {"role": "MEMBER"}, "admin")
        self.assertEqual(200, self.api("DELETE", roles + "/LE_TAN", who="admin")[0])

    def test_custom_tier(self):
        uid, h = self.new_user()
        tiers, t = "/api/v1/users/tiers", slot(9, 11)
        self.assertEqual(403, self.api("GET", tiers, who="manager")[0])
        self.assertEqual(400, self.api("POST", tiers, {"name": "Bạc", "discountPct": 95}, "admin")[0])
        self.assertEqual(201, self.api("POST", tiers, {"name": "Bạc", "discountPct": 10, "noPeak": False}, "admin")[0])
        self.assertEqual(200, self.api("PATCH", "/api/v1/users/" + uid, {"membershipTier": "BAC"}, "admin")[0])

        def price():
            path = "/api/v1/bookings/quote?" + urlencode({"spaceId": A1, **t})
            return call(PORT, "GET", path, None, h)[1]
        q = price()  # 300.000 + 20% cao diem - 10%
        self.assertEqual((324000, 60000, 36000, "MemberPricingStrategy"),
                         (q["totalAmount"], q["peakSurcharge"], q["memberDiscount"], q["strategy"]))
        self.api("PUT", tiers + "/BAC", {"name": "Bạc", "discountPct": 20, "noPeak": True}, "admin")
        self.assertEqual(240000, price()["totalAmount"])
        self.assertEqual(409, self.api("DELETE", tiers + "/BAC", who="admin")[0])
        self.assertEqual(400, self.api("DELETE", tiers + "/STANDARD", who="admin")[0])
        self.api("PATCH", "/api/v1/users/" + uid, {"membershipTier": "STANDARD"}, "admin")
        self.assertEqual(200, self.api("DELETE", tiers + "/BAC", who="admin")[0])

    def test_sample_orders(self):
        self.assertEqual(401, self.api("POST", "/api/v1/demo/sample")[0])
        self.assertEqual(403, self.api("GET", "/api/v1/users/directory", who="member")[0])
        _, mine = self.book("member")
        status, r = self.api("POST", "/api/v1/demo/sample", {}, "manager")
        self.assertEqual(200, status)
        self.assertGreater(r["added"], 20)
        self.assertEqual(0, self.api("POST", "/api/v1/demo/sample", {}, "manager")[1]["added"])
        orders = [b for b in self.api("GET", "/api/v1/bookings", who="manager")[1] if b["id"] != mine["id"]]
        names = {u["id"] for u in self.api("GET", "/api/v1/users/directory", who="manager")[1]}
        paid = {p["bookingId"] for p in self.api("GET", "/api/v1/payments", who="manager")[1]}
        self.assertTrue(all(b["bookingCode"].startswith("MAU-") and b["userId"] in names and b["id"] in paid
                            for b in orders))
        b = next(b for b in orders if b["status"] == "CONFIRMED")
        self.assertEqual(200, self.api("POST", "/api/v1/bookings/%s/cancel" % b["id"], {}, "manager")[0])
        self.api("POST", "/api/v1/demo/reset")
        self.assertEqual([], self.api("GET", "/api/v1/bookings", who="manager")[1])
        self.assertFalse(any("(mẫu)" in u["fullName"] for u in
                             self.api("GET", "/api/v1/users/directory", who="manager")[1]))

    def test_register_and_refresh(self):
        email = "u%d@wsh.vn" % time.time_ns()
        status, r = self.api("POST", "/api/v1/auth/register",
                             {"email": email, "password": "secret1", "fullName": "A", "role": "ADMIN"})
        self.assertEqual((201, "MEMBER"), (status, r["user"]["role"]))
        self.assertEqual(200, self.api("POST", "/api/v1/auth/refresh", {"refreshToken": r["refreshToken"]})[0])
        self.assertEqual(401, self.api("POST", "/api/v1/auth/refresh", {"refreshToken": r["refreshToken"]})[0])

    def test_webhook_signature(self):
        raw = json.dumps({"bookingId": "x", "success": True}).encode()
        self.assertEqual(401, call(PORT, "POST", "/api/v1/payments/webhook/VNPAY", raw, {"X-Signature": "sai"})[0])

    def test_space_management(self):
        body = {"branchId": "10000000-0000-0000-0000-000000000001", "code": "T-%d" % time.time_ns(), "name": "Phòng test",
                "spaceType": "HOT_DESK", "capacity": 1, "hourlyRate": 30000, "amenities": ["Wifi6"]}
        self.assertEqual(403, self.api("POST", "/api/v1/spaces", body, "member")[0])
        status, s = self.api("POST", "/api/v1/spaces", body, "manager")
        self.assertEqual(201, status)
        self.assertEqual(50000, self.api("PUT", "/api/v1/spaces/" + s["id"], {"hourlyRate": 50000}, "manager")[1]["hourlyRate"])
        self.assertEqual(200, self.api("DELETE", "/api/v1/spaces/" + s["id"], who="manager")[0])
        self.assertEqual(400, self.book(space=s["id"])[0])

    # ------------------------------------------------------------- Co lap loi
    def test_notification_down_then_catches_up(self):
        self.api("POST", "/api/v1/demo/services/notification-service/stop")
        try:
            b = self.confirmed(space=A2)
            self.assertEqual(503, self.api("GET", "/api/v1/notifications", who="member")[0])
        finally:
            self.api("POST", "/api/v1/demo/services/notification-service/start")
        self.until(lambda: any(n["qrPayload"] == b["qrToken"] for n in
                               (lambda r: r[1] if r[0] == 200 else [])(self.api("GET", "/api/v1/notifications", who="member"))),
                   "Notification không nhận bù sự kiện", 25)

    def test_search_survives_booking_down(self):
        self.api("POST", "/api/v1/demo/services/booking-service/stop")
        try:
            times = slot(9, 11)
            status, spaces = self.api("GET", "/api/v1/spaces/available?startTime=%s&endTime=%s" % (
                times["startTime"].replace("+", "%2B"), times["endTime"].replace("+", "%2B")))
            self.assertEqual(200, status)
            self.assertTrue(spaces and all(s["available"] is None for s in spaces))
        finally:
            self.api("POST", "/api/v1/demo/services/booking-service/start")
            self.until(lambda: self.api("GET", "/api/v1/bookings", who="member")[0] == 200, "Booking chưa hồi phục", 25)
            time.sleep(1.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
