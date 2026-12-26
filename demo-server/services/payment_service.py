"""Payment Service (payment_db): FR-11 thanh toan da cong + webhook HMAC, FR-12 hoan tien.

FACTORY METHOD PATTERN: PaymentGatewayFactory
"""
import hashlib
import hmac
import json
import os
import uuid
from abc import ABC, abstractmethod
from urllib.parse import urlencode

from common import (MESSAGING_SCHEMA, ApiError, App, Database, iso, now, outbox_add,
                    port_from_argv, start_consumer, start_outbox_relay)

app = App("payment-service")
db = Database("payment_db", MESSAGING_SCHEMA + """
CREATE TABLE IF NOT EXISTS payment_transactions(
  id TEXT PRIMARY KEY, booking_id TEXT UNIQUE NOT NULL, user_id TEXT NOT NULL, provider TEXT NOT NULL,
  amount INTEGER NOT NULL, status TEXT NOT NULL, provider_ref TEXT, payment_url TEXT,
  refund_amount INTEGER DEFAULT 0, paid_at TEXT, branch_id TEXT);
""")


# ===================================================== FACTORY METHOD PATTERN
class PaymentGateway(ABC):
    provider = ""

    @abstractmethod
    def initiate(self, booking_id, amount):
        """Tra ve (provider_ref, payment_url)."""

    @abstractmethod
    def refund(self, provider_ref, amount):
        """Goi API hoan tien (sandbox), tra ve ma hoan tien."""

    def _secret(self):
        return os.environ.get(self.provider + "_SECRET", self.provider.lower() + "-sandbox-secret").encode()

    def sign(self, raw):
        return hmac.new(self._secret(), raw, hashlib.sha256).hexdigest()

    def verify(self, raw, signature):
        return hmac.compare_digest(self.sign(raw).encode(), (signature or "").encode())


class VNPayGateway(PaymentGateway):
    provider = "VNPAY"

    def initiate(self, booking_id, amount):
        ref = "VNP-" + uuid.uuid4().hex[:10].upper()
        return ref, "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?" + urlencode(
            {"vnp_TxnRef": ref, "vnp_Amount": amount * 100, "vnp_OrderInfo": booking_id})

    def refund(self, provider_ref, amount):
        return "VNP-RF-" + provider_ref


class StripeGateway(PaymentGateway):
    provider = "STRIPE"

    def initiate(self, booking_id, amount):
        ref = "pi_" + uuid.uuid4().hex[:16]
        return ref, "https://checkout.stripe.com/c/pay/" + ref

    def refund(self, provider_ref, amount):
        return "re_" + provider_ref


class MoMoGateway(PaymentGateway):
    """Them cong moi chi can them 1 class, khong sua code cu (OCP)."""
    provider = "MOMO"

    def initiate(self, booking_id, amount):
        ref = "MOMO" + uuid.uuid4().hex[:10].upper()
        return ref, "https://test-payment.momo.vn/pay/" + ref

    def refund(self, provider_ref, amount):
        return "MOMO-RF-" + provider_ref


class PaymentGatewayFactory:
    def __init__(self, gateways):
        self._gateways = {g.provider: g for g in gateways}

    def get_gateway(self, provider):
        gateway = self._gateways.get(str(provider).upper())
        if not gateway:
            raise ApiError(400, "Chưa hỗ trợ cổng thanh toán: %s" % provider)
        return gateway


factory = PaymentGatewayFactory([VNPayGateway(), StripeGateway(), MoMoGateway()])


# ================================================================== Nghiep vu
def view(p):
    return {"id": p["id"], "bookingId": p["booking_id"], "provider": p["provider"], "amount": p["amount"],
            "status": p["status"], "providerRef": p["provider_ref"], "providerUrl": p["payment_url"],
            "refundAmount": p["refund_amount"], "paidAt": p["paid_at"],
            "branchId": p["branch_id"]}


def find(con, booking_id):
    row = con.execute("SELECT * FROM payment_transactions WHERE booking_id=?", (booking_id,)).fetchone()
    return dict(row) if row else None


def must_find(booking_id, req=None):
    rows = db.query("SELECT * FROM payment_transactions WHERE booking_id=?", (booking_id,))
    if not rows:
        raise ApiError(404, "Giao dịch chưa được khởi tạo, thử lại sau giây lát.")
    if req and rows[0]["user_id"] != req.user["sub"] and not (
            req.can("payment:all") and req.in_scope(rows[0]["branch_id"])):
        raise ApiError(403, "Giao dịch này không thuộc về bạn.")
    return rows[0]


def do_refund(con, p, amount):
    refund_ref = factory.get_gateway(p["provider"]).refund(p["provider_ref"], amount)
    con.execute("UPDATE payment_transactions SET status='REFUNDED', refund_amount=? WHERE id=?", (amount, p["id"]))
    outbox_add(con, "payment.refunded", p["booking_id"], {
        "bookingId": p["booking_id"], "userId": p["user_id"], "refundAmount": amount, "refundRef": refund_ref,
        "branchId": p["branch_id"]})


def on_event(con, key, data):
    p = find(con, data["bookingId"])
    if key == "booking.created" and not p:
        ref, url = factory.get_gateway(data["provider"]).initiate(data["bookingId"], data["amount"])
        con.execute("INSERT INTO payment_transactions(id,booking_id,user_id,provider,amount,status,provider_ref,"
                    "payment_url,branch_id) VALUES(?,?,?,?,?,'PENDING',?,?,?)",
                    (str(uuid.uuid4()), data["bookingId"], data["userId"], data["provider"], data["amount"], ref, url,
                     data.get("branchId")))
    elif key == "booking.cancelled" and p:
        if p["status"] == "PENDING":
            con.execute("UPDATE payment_transactions SET status='CANCELLED' WHERE id=?", (p["id"],))
        elif p["status"] == "SUCCEEDED" and data["refundAmount"] > 0:
            do_refund(con, p, data["refundAmount"])


def handle_webhook(provider, raw, signature):
    if not factory.get_gateway(provider).verify(raw, signature):
        raise ApiError(401, "Chữ ký HMAC của webhook không hợp lệ.")
    data = json.loads(raw)
    with db.tx() as con:
        p = find(con, data.get("bookingId"))
        if not p or p["provider"] != provider.upper() or p["provider_ref"] != data.get("providerRef"):
            raise ApiError(404, "Không tìm thấy giao dịch khớp với webhook.")
        success = data.get("success") is True
        if p["status"] == "PENDING":  # webhook gui lai lan 2 se bi bo qua (idempotent)
            con.execute("UPDATE payment_transactions SET status=?, paid_at=? WHERE id=?",
                        ("SUCCEEDED" if success else "FAILED", iso(now()) if success else None, p["id"]))
            outbox_add(con, "payment.succeeded" if success else "payment.failed", p["booking_id"],
                       {"bookingId": p["booking_id"], "userId": p["user_id"], "provider": p["provider"],
                        "providerRef": p["provider_ref"]})
        elif p["status"] == "CANCELLED" and success:  # tra tien sau khi don da bi huy
            con.execute("UPDATE payment_transactions SET paid_at=? WHERE id=?", (iso(now()), p["id"]))
            do_refund(con, p, p["amount"])
        return view(find(con, p["booking_id"]))


# ========================================================================== API
@app.route("POST", "/api/v1/payments/webhook/{provider}")
def webhook(req, provider):
    return handle_webhook(provider, req.raw, req.headers.get("X-Signature"))


@app.route("POST", "/api/v1/payments/sandbox/{bookingId}", "payment:own")
def sandbox(req, booking_id):
    """Dong vai cong thanh toan: ky payload bang secret cua cong roi goi webhook."""
    p = must_find(booking_id, req)
    raw = json.dumps({"bookingId": booking_id, "providerRef": p["provider_ref"],
                      "success": req.body.get("success", True) is True}).encode()
    return handle_webhook(p["provider"], raw, factory.get_gateway(p["provider"]).sign(raw))


@app.route("GET", "/api/v1/payments/checkout/{bookingId}", "payment:own")
def checkout(req, booking_id):
    return view(must_find(booking_id, req))


@app.route("GET", "/api/v1/payments", "payment:all")
def transactions(req):
    where, args = req.scope_sql()
    return [view(p) for p in db.query(
        "SELECT * FROM payment_transactions WHERE %s ORDER BY rowid DESC LIMIT 200" % where, args)]


@app.route("POST", "/internal/sample")
def add_samples(req):
    with db.tx() as con:
        for s in req.body["payments"]:
            ref, url = factory.get_gateway(s["provider"]).initiate(s["bookingId"], s["amount"])
            con.execute("INSERT OR IGNORE INTO payment_transactions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()), s["bookingId"], s["userId"], s["provider"], s["amount"], s["status"], ref,
                         url, s["refundAmount"], None if s["status"] == "FAILED" else s["paidAt"],
                         s["branchId"]))
    return {"ok": True}


@app.route("POST", "/internal/reset")
def reset(req):
    with db.tx() as con:
        for table in ("payment_transactions", "outbox_events", "processed_events"):
            con.execute("DELETE FROM " + table)
    return {"ok": True}


if __name__ == "__main__":
    start_outbox_relay(db, "payment-service")
    start_consumer(db, "payment.queue", ["booking.created", "booking.cancelled"], on_event)
    app.serve(port_from_argv(4))
