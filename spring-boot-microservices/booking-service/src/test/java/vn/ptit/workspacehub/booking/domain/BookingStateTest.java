package vn.ptit.workspacehub.booking.domain;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class BookingStateTest {
    private static final Instant START = Instant.parse("2027-01-04T02:00:00Z");

    private static Booking booking() {
        return new Booking(UUID.randomUUID(), "a@wsh.vn", UUID.randomUUID(), START, START.plus(Duration.ofHours(2)),
                new BigDecimal("360000"), "PeakHourPricingStrategy", "VNPAY", START.minus(Duration.ofDays(3)));
    }

    @Test
    void tc06_pendingHoldCannotCheckIn() {
        Booking b = booking();
        assertThrows(IllegalStateException.class, () -> b.checkIn("x", START));
        assertEquals(BookingStatus.PENDING_HOLD, b.getStatus());
    }

    @Test
    void happyPathToCompleted() {
        Booking b = booking();
        b.confirm();
        assertNotNull(b.getQrToken());
        b.checkIn(b.getQrToken(), START.minus(Duration.ofMinutes(10)));
        assertEquals(BookingStatus.CHECKED_IN, b.getStatus());
        b.complete();
        assertEquals(BookingStatus.COMPLETED, b.getStatus());
    }

    @Test
    void checkInOnlyWithin15MinutesAndWithRightQr() {
        Booking b = booking();
        b.confirm();
        assertThrows(IllegalStateException.class, () -> b.checkIn(b.getQrToken(), START.minus(Duration.ofMinutes(16))));
        assertThrows(IllegalStateException.class, () -> b.checkIn(b.getQrToken(), START.plus(Duration.ofMinutes(16))));
        assertThrows(IllegalStateException.class, () -> b.checkIn("sai", START));
    }

    @Test
    void tc05_cancelConfirmedThenRefundHalf() {
        Booking b = booking();
        b.confirm();
        b.cancel("đổi lịch", 50);
        assertEquals(0, new BigDecimal("180000").compareTo(b.getRefundAmount()));
        b.refund();
        assertEquals(BookingStatus.REFUNDED, b.getStatus());
    }

    @Test
    void terminalStatesRejectEverything() {
        Booking b = booking();
        b.expire("quá hạn");
        assertThrows(IllegalStateException.class, b::confirm);
        assertThrows(IllegalStateException.class, () -> b.cancel("x", 0));
        assertThrows(IllegalStateException.class, b::refund);
    }
}
