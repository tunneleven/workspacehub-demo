"""Mien nghiep vu Booking: STRATEGY PATTERN (gia, hoan tien) va STATE PATTERN (vong doi 7 trang thai)."""
from abc import ABC, abstractmethod
from datetime import timedelta
import secrets

from common import VN_TZ, ApiError


# ========================================================== STRATEGY: tinh gia
PEAK_PCT = 20


class PricingContext:
    def __init__(self, start, membership=None):
        local = start.astimezone(VN_TZ)
        minutes = local.hour * 60 + local.minute
        # BR-03: 09:00-11:30 va 14:00-17:00, thu Hai den thu Sau (xet theo gio bat dau)
        self.peak_hour = local.weekday() < 5 and (540 <= minutes < 690 or 840 <= minutes < 1020)
        m = membership or {}  # uu dai cua hang, cau hinh o User Service
        self.tier, self.tier_name = m.get("code", "STANDARD"), m.get("name", "")
        self.discount_pct, self.no_peak = m.get("discountPct", 0), m.get("noPeak", False)
        self.has_benefit = self.discount_pct > 0 or self.no_peak
        self.surcharge_pct = PEAK_PCT if self.peak_hour and not self.no_peak else 0


class PricingStrategy(ABC):
    @abstractmethod
    def supports(self, ctx): ...

    @abstractmethod
    def calculate(self, base, ctx): ...


class MemberPricingStrategy(PricingStrategy):
    """Hang co uu dai: ap dung phu thu (neu hang khong duoc mien) roi moi giam gia."""

    def supports(self, ctx):
        return ctx.has_benefit

    def calculate(self, base, ctx):
        return round(base * (100 + ctx.surcharge_pct) / 100 * (100 - ctx.discount_pct) / 100)


class GoldMemberPricingStrategy(MemberPricingStrategy):
    def supports(self, ctx):
        return ctx.tier == "GOLD" and ctx.has_benefit


class PeakHourPricingStrategy(PricingStrategy):
    def supports(self, ctx):
        return ctx.peak_hour

    def calculate(self, base, ctx):
        return round(base * (100 + PEAK_PCT) / 100)


class StandardPricingStrategy(PricingStrategy):
    def supports(self, ctx):
        return True

    def calculate(self, base, ctx):
        return round(base)


# Chon chien luoc dau tien phu hop, nen thu tu co y nghia
PRICING = [GoldMemberPricingStrategy(), MemberPricingStrategy(), PeakHourPricingStrategy(), StandardPricingStrategy()]
PROMO_CODES = {"WELCOME10": 10, "PTIT20": 20}  # ma -> % giam


def price_services(space, codes, hours):
    """Dich vu tinh phi khach chon them. Tra ve ban chup de luu vao don, sau nay doi gia khong anh huong."""
    offered = {s["code"]: s for s in space.get("services", []) if s["price"] > 0}
    if not set(codes) <= set(offered):
        raise ApiError(400, "Phòng này không còn cung cấp dịch vụ bạn chọn.")
    return [{"code": s["code"], "name": s["name"], "price": s["price"], "unit": s["unit"],
             "amount": round(s["price"] * (hours if s["unit"] == "HOUR" else 1))}
            for s in offered.values() if s["code"] in codes]


def quote(hourly_rate, start, end, membership=None, promo_code=None, services=()):
    ctx = PricingContext(start, membership)
    strategy = next(s for s in PRICING if s.supports(ctx))
    base = hourly_rate * int((end - start).total_seconds() // 60) / 60
    subtotal = strategy.calculate(base, ctx)
    surcharge = round(base * ctx.surcharge_pct / 100)
    code = (promo_code or "").strip().upper()
    if code and code not in PROMO_CODES:
        raise ApiError(400, "Mã khuyến mãi không hợp lệ.")
    pct = PROMO_CODES.get(code, 0)
    extra = sum(s["amount"] for s in services)  # hang va ma khuyen mai chi giam tien phong
    return {"strategy": type(strategy).__name__, "peakHour": ctx.peak_hour, "goldMember": ctx.tier == "GOLD",
            "peakSurcharge": surcharge, "memberTier": ctx.tier_name, "memberDiscountPct": ctx.discount_pct,
            "memberDiscount": round(base) + surcharge - subtotal,
            "promoDiscountPct": pct, "promoDiscount": subtotal - round(subtotal * (100 - pct) / 100),
            "services": list(services), "servicesAmount": extra,
            "subtotal": subtotal, "totalAmount": round(subtotal * (100 - pct) / 100) + extra}


# ======================================================= STRATEGY: hoan tien BR-04
class RefundPolicy(ABC):
    percent = 0

    @abstractmethod
    def supports(self, before_start): ...


class FullRefundPolicy(RefundPolicy):
    percent = 100

    def supports(self, before_start):
        return before_start >= timedelta(hours=24)


class HalfRefundPolicy(RefundPolicy):
    percent = 50

    def supports(self, before_start):
        return timedelta(hours=2) <= before_start < timedelta(hours=24)


class NoRefundPolicy(RefundPolicy):
    def supports(self, before_start):
        return before_start < timedelta(hours=2)


REFUND = [FullRefundPolicy(), HalfRefundPolicy(), NoRefundPolicy()]


def refund_percent(before_start):
    return next(p for p in REFUND if p.supports(before_start)).percent


# =============================================================== STATE PATTERN
class BookingState:
    """Mac dinh moi thao tac deu bi chan; tung trang thai chi mo dung thao tac hop le."""
    name = ""

    def _deny(self, action):
        raise ApiError(400, "Không thể %s khi đơn đang ở trạng thái %s." % (action, self.name))

    def confirm(self, booking):
        self._deny("xác nhận")

    def check_in(self, booking, qr_token, now):
        self._deny("check-in")

    def cancel(self, booking, reason, now):
        self._deny("hủy")

    def cancel_by_host(self, booking, reason):
        """Ben cho thue huy (phong bao tri): khong phu thuoc thoi diem, da tra tien thi hoan 100%."""
        self._deny("hủy")

    def expire(self, booking, reason):
        self._deny("cho hết hạn")

    def complete(self, booking):
        self._deny("hoàn tất")

    def refund(self, booking):
        self._deny("hoàn tiền")


class PendingHoldState(BookingState):
    name = "PENDING_HOLD"

    def confirm(self, b):
        b["status"] = "CONFIRMED"
        b["qr_token"] = "QR-%s-%s" % (b["booking_code"], secrets.token_hex(6).upper())

    def check_in(self, b, qr_token, now):
        raise ApiError(400, "Không thể check-in đơn chưa thanh toán (PENDING_HOLD).")

    def cancel(self, b, reason, now):
        b["status"], b["cancel_reason"] = "CANCELLED", reason

    def cancel_by_host(self, b, reason):
        b["status"], b["cancel_reason"] = "CANCELLED", reason

    def expire(self, b, reason):
        b["status"], b["cancel_reason"] = "EXPIRED", reason


class ConfirmedState(BookingState):
    name = "CONFIRMED"

    def check_in(self, b, qr_token, now):
        if not qr_token or not secrets.compare_digest(str(qr_token), b["qr_token"]):
            raise ApiError(400, "Mã QR không khớp với đơn đặt chỗ.")
        window = timedelta(minutes=15)  # FR-08
        if not b["start"] - window <= now <= b["start"] + window:
            raise ApiError(400, "Chỉ được check-in từ 15 phút trước đến 15 phút sau giờ bắt đầu.")
        b["status"] = "CHECKED_IN"

    def cancel(self, b, reason, now):
        if now >= b["start"]:
            raise ApiError(400, "Đã đến giờ sử dụng, không thể hủy đơn.")
        b["status"], b["cancel_reason"] = "CANCELLED", reason
        b["refund_pct"] = refund_percent(b["start"] - now)
        b["refund_amount"] = round(b["total_amount"] * b["refund_pct"] / 100)

    def cancel_by_host(self, b, reason):
        b["status"], b["cancel_reason"] = "CANCELLED", reason
        b["refund_pct"], b["refund_amount"] = 100, b["total_amount"]

    def expire(self, b, reason):  # BR-05 no-show
        b["status"], b["cancel_reason"] = "EXPIRED", reason


class CheckedInState(BookingState):
    name = "CHECKED_IN"

    def complete(self, b):
        b["status"] = "COMPLETED"


class CancelledState(BookingState):
    name = "CANCELLED"

    def refund(self, b):
        b["status"] = "REFUNDED"


class CompletedState(BookingState):
    name = "COMPLETED"


class ExpiredState(BookingState):
    name = "EXPIRED"


class RefundedState(BookingState):
    name = "REFUNDED"


STATES = {s.name: s() for s in (PendingHoldState, ConfirmedState, CheckedInState, CompletedState,
                               CancelledState, ExpiredState, RefundedState)}


def state_of(booking):
    return STATES[booking["status"]]
