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
            raise RuntimeError("Server không khởi động được")
        cls.tokens = {}
        for name in ("member", "gold", "manager", "admin"):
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
