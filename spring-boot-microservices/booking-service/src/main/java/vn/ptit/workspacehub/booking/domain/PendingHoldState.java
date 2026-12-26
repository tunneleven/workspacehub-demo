package vn.ptit.workspacehub.booking.domain;

import java.time.Instant;

public class PendingHoldState implements BookingState {
    @Override
    public void confirm(Booking booking) {
        booking.generateQrToken();
        booking.transitionTo(BookingStatus.CONFIRMED);
    }

    @Override
    public void checkIn(Booking booking, String qrToken, Instant now) {
        throw new IllegalStateException("Không thể check-in đơn chưa thanh toán.");
    }

    @Override
    public void cancel(Booking booking, String reason, int refundPercent) {
        booking.close(BookingStatus.CANCELLED, reason, 0); // chua tra tien nen khong co gi de hoan
    }

    @Override
    public void expire(Booking booking, String reason) {
        booking.close(BookingStatus.EXPIRED, reason, 0);
    }
}
