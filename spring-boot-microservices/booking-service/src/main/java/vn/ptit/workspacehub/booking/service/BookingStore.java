package vn.ptit.workspacehub.booking.service;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.ptit.workspacehub.booking.domain.Booking;
import vn.ptit.workspacehub.booking.domain.BookingRepository;
import vn.ptit.workspacehub.booking.domain.BookingStatus;
import vn.ptit.workspacehub.booking.pricing.RefundPolicy;
import vn.ptit.workspacehub.common.messaging.DomainEvent;
import vn.ptit.workspacehub.common.outbox.OutboxService;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.common.web.ApiException;

/** Moi phuong thuc la mot transaction: doi trang thai don va ghi outbox cung luc. */
@Service
public class BookingStore {
    private final BookingRepository bookings;
    private final OutboxService outbox;
    private final Clock clock;

    public BookingStore(BookingRepository bookings, OutboxService outbox, Clock clock) {
        this.bookings = bookings;
        this.outbox = outbox;
        this.clock = clock;
    }

    /** saveAndFlush de vi pham Exclusion Constraint (lop 2) lo ra ngay tai day. */
    @Transactional
    public Booking create(Booking booking) {
        Booking saved = bookings.saveAndFlush(booking);
        outbox.add(DomainEvent.BOOKING_CREATED, saved.getId(), payload(saved));
        return saved;
    }

    @Transactional(readOnly = true)
    public Booking get(UUID id, CurrentUser user) {
        return owned(id, user);
    }

    @Transactional
    public Booking checkIn(UUID id, String qrToken, CurrentUser user) {
        Booking b = owned(id, user);
        attempt(() -> b.checkIn(qrToken, clock.instant()));
        return bookings.saveAndFlush(b);
    }

    @Transactional
    public Booking cancel(UUID id, String reason, CurrentUser user) {
        Booking b = owned(id, user);
        Duration beforeStart = Duration.between(clock.instant(), b.getStartTime());
        if (b.getStatus() == BookingStatus.CONFIRMED && (beforeStart.isNegative() || beforeStart.isZero())) {
            throw ApiException.badRequest("Đã đến giờ sử dụng, không thể hủy đơn.");
        }
        attempt(() -> b.cancel(reason == null ? "Khách hàng hủy đơn" : reason, RefundPolicy.percentFor(beforeStart)));
        Booking saved = bookings.saveAndFlush(b);
        publishCancelled(saved, false);
        return saved;
    }

    /** Phan ung cua Booking Service trong Saga (choreography). */
    @Transactional
    public void onPaymentEvent(DomainEvent event) {
        if (!outbox.firstTime(event.eventId())) {
            return;
        }
        Booking b = find(event.aggregateId());
        BookingStatus status = b.getStatus();
        switch (event.type()) {
            case DomainEvent.PAYMENT_SUCCEEDED -> {
                if (status == BookingStatus.PENDING_HOLD) {
                    b.confirm();
                    outbox.add(DomainEvent.BOOKING_CONFIRMED, b.getId(), payload(b));
                } else if (status == BookingStatus.CANCELLED || status == BookingStatus.EXPIRED) {
                    publishCancelled(b, true); // tien ve sau khi da nha cho: hoan lai 100%
                }
            }
            case DomainEvent.PAYMENT_FAILED -> {
                if (status == BookingStatus.PENDING_HOLD) {
                    b.cancel("Thanh toán thất bại (Saga bù trừ)", 0);
                    publishCancelled(b, false);
                }
            }
            case DomainEvent.PAYMENT_REFUNDED -> {
                if (status == BookingStatus.CANCELLED) {
                    b.refund();
                }
            }
            default -> { }
        }
    }

    /** BR-02 va BR-05. Kiem tra lai trang thai vi replica khac co the da xu ly. */
    @Transactional
    public void expire(UUID id, BookingStatus expected, String reason) {
        Booking b = find(id);
        if (b.getStatus() == expected) {
            b.expire(reason);
            publishCancelled(b, false);
        }
    }

    @Transactional
    public void complete(UUID id) {
        Booking b = find(id);
        if (b.getStatus() == BookingStatus.CHECKED_IN) {
            b.complete();
        }
    }

    private Booking find(UUID id) {
        return bookings.findById(id).orElseThrow(() -> ApiException.notFound("Không tìm thấy đơn đặt chỗ."));
    }

    private Booking owned(UUID id, CurrentUser user) {
        Booking b = find(id);
        if (!b.getUserId().equals(user.id()) && !user.isStaff()) {
            throw ApiException.forbidden("Đơn này không thuộc về bạn.");
        }
        return b;
    }

    /** State Pattern nem IllegalStateException, doi thanh HTTP 400. */
    private static void attempt(Runnable action) {
        try {
            action.run();
        } catch (IllegalStateException e) {
            throw ApiException.badRequest(e.getMessage());
        }
    }

    private void publishCancelled(Booking b, boolean refundAll) {
        Map<String, Object> data = payload(b);
        data.put("reason", b.getCancelReason());
        data.put("refundPct", refundAll ? 100 : b.getRefundPct());
        data.put("refundAmount", refundAll ? b.getTotalAmount() : b.getRefundAmount());
        outbox.add(DomainEvent.BOOKING_CANCELLED, b.getId(), data);
    }

    private static Map<String, Object> payload(Booking b) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("bookingId", b.getId());
        m.put("bookingCode", b.getBookingCode());
        m.put("userId", b.getUserId());
        m.put("userEmail", b.getUserEmail());
        m.put("amount", b.getTotalAmount());
        m.put("provider", b.getPaymentProvider());
        m.put("qrToken", b.getQrToken());
        m.put("startTime", b.getStartTime().toString());
        return m;
    }

    public Instant now() { return clock.instant(); }
}
