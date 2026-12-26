package vn.ptit.workspacehub.booking.web;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;
import vn.ptit.workspacehub.booking.domain.Booking;

public record BookingResponse(UUID id, String bookingCode, UUID userId, UUID spaceId, Instant startTime,
                              Instant endTime, BigDecimal totalAmount, String status, String qrToken,
                              String pricingStrategy, String paymentProvider, int refundPct, BigDecimal refundAmount,
                              String cancelReason, Long version, Instant createdAt, String paymentUrl) {
    public static BookingResponse of(Booking b) {
        return new BookingResponse(b.getId(), b.getBookingCode(), b.getUserId(), b.getSpaceId(), b.getStartTime(),
                b.getEndTime(), b.getTotalAmount(), b.getStatus().name(), b.getQrToken(), b.getPricingStrategy(),
                b.getPaymentProvider(), b.getRefundPct(), b.getRefundAmount(), b.getCancelReason(), b.getVersion(),
                b.getCreatedAt(), "/api/v1/payments/checkout/" + b.getId());
    }
}
