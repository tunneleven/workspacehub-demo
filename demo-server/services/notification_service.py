"""Notification Service (notif_db): FR-13. OBSERVER PATTERN qua RabbitMQ topic exchange.

Booking Service (Subject) khong biet service nay ton tai; no chi phat su kien.
Ban Spring Boot luu MongoDB; ban demo luu tai lieu JSON trong SQLite.
"""
import json
import uuid
from datetime import timedelta

from common import (MESSAGING_SCHEMA, App, Database, every, iso, now, parse_time,
                    port_from_argv, start_consumer)

app = App("notification-service")
db = Database("notif_db", MESSAGING_SCHEMA + """
CREATE TABLE IF NOT EXISTS notification_logs(seq INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, doc TEXT,
  branch_id TEXT);
CREATE TABLE IF NOT EXISTS reminders(booking_id TEXT PRIMARY KEY, user_id TEXT, booking_code TEXT, start_time TEXT,
  branch_id TEXT);
""")


def notify(con, event, user_id, booking_id, branch_id, message, qr=None):
    doc = {"id": str(uuid.uuid4()), "event": event, "bookingId": booking_id, "userId": user_id,
           "channel": "EMAIL+PUSH", "message": message, "qrPayload": qr,
           "deliveryStatus": "SENT", "sentAt": iso(now())}
    con.execute("INSERT INTO notification_logs(user_id,doc,branch_id) VALUES(?,?,?)",
                (user_id, json.dumps(doc), branch_id))


def money(n):
    return "{:,}đ".format(int(n)).replace(",", ".")


def on_event(con, key, d):
    bid, uid, branch = d["bookingId"], d["userId"], d.get("branchId")
    if key == "booking.confirmed":
        notify(con, key, uid, bid, branch, "Đặt chỗ %s thành công. Dùng mã QR để check-in." % d["bookingCode"], d["qrToken"])
        con.execute("INSERT OR REPLACE INTO reminders VALUES(?,?,?,?,?)",
                    (bid, uid, d["bookingCode"], d["startTime"], branch))
    elif key == "booking.cancelled":
        con.execute("DELETE FROM reminders WHERE booking_id=?", (bid,))
        notify(con, key, uid, bid, branch, "Đơn %s đã đóng. Lý do: %s" % (d["bookingCode"], d["reason"]))
    elif key == "payment.refunded":
        notify(con, key, uid, bid, branch, "Biên lai hoàn tiền %s (mã %s)." % (money(d["refundAmount"]), d["refundRef"]))


def send_reminders():
    """Nhac lich truoc 30 phut."""
    limit = iso(now() + timedelta(minutes=30))
    if not db.query("SELECT 1 FROM reminders WHERE start_time<=? LIMIT 1", (limit,)):
        return
    with db.tx() as con:
        for r in con.execute("SELECT * FROM reminders WHERE start_time<=?", (limit,)).fetchall():
            con.execute("DELETE FROM reminders WHERE booking_id=?", (r["booking_id"],))
            if parse_time(r["start_time"]) > now():
                notify(con, "booking.reminder", r["user_id"], r["booking_id"], r["branch_id"],
                       "Nhắc lịch: đơn %s sắp bắt đầu trong 30 phút." % r["booking_code"])


@app.route("GET", "/api/v1/notifications", "notification:own")
def list_notifications(req):
    if req.can("notification:all"):
        where, args = req.scope_sql()
        rows = db.query("SELECT doc FROM notification_logs WHERE user_id=? OR %s ORDER BY seq DESC LIMIT 50" % where,
                        (req.user["sub"],) + args)
    else:
        rows = db.query("SELECT doc FROM notification_logs WHERE user_id=? ORDER BY seq DESC LIMIT 50",
                        (req.user["sub"],))
    return [json.loads(r["doc"]) for r in rows]


@app.route("POST", "/internal/reset")
def reset(req):
    with db.tx() as con:
        for table in ("notification_logs", "reminders", "processed_events"):
            con.execute("DELETE FROM " + table)
    return {"ok": True}


if __name__ == "__main__":
    start_consumer(db, "notification.queue", ["booking.confirmed", "booking.cancelled", "payment.refunded"], on_event)
    every(1, send_reminders)
    app.serve(port_from_argv(5))
