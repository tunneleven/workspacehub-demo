package vn.ptit.workspacehub.booking.domain;

import java.time.Duration;
import java.time.Instant;

public class ConfirmedState implements BookingState {
    private static final Duration WINDOW = Duration.ofMinutes(15);

    @Override
    public void checkIn(Booking booking, String qrToken, Instant now) {
        if (!booking.getQrToken().equals(qrToken)) {
            throw new IllegalStateException("Mã QR không khớp với đơn đặt chỗ.");
        }
        Instant start = booking.getStartTime();
        if (now.isBefore(start.minus(WINDOW)) || now.isAfter(start.plus(WINDOW))) {
            throw new IllegalStateException("Chỉ được check-in từ 15 phút trước đến 15 phút sau giờ bắt đầu.");
        }
        booking.transitionTo(BookingStatus.CHECKED_IN);
    }

    @Override
    public void cancel(Booking booking, String reason, int refundPercent) {
        booking.close(BookingStatus.CANCELLED, reason, refundPercent);
    }

    /** BR-05: khach khong den. */
    @Override
    public void expire(Booking booking, String reason) {
        booking.close(BookingStatus.EXPIRED, reason, 0);
    }
}
