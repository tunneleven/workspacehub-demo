package vn.ptit.workspacehub.booking.pricing;

import java.time.DayOfWeek;
import java.time.Instant;
import java.time.LocalTime;
import java.time.ZonedDateTime;
import vn.ptit.workspacehub.booking.domain.Booking;

public record PricingContext(boolean isPeakHour, boolean isGoldMember) {

    /** BR-03: 09:00-11:30 va 14:00-17:00, thu Hai den thu Sau (xet theo gio bat dau). */
    public static PricingContext of(Instant start, boolean gold) {
        ZonedDateTime local = start.atZone(Booking.VN);
        LocalTime t = local.toLocalTime();
        boolean weekday = local.getDayOfWeek().getValue() <= DayOfWeek.FRIDAY.getValue();
        return new PricingContext(weekday && (between(t, 9, 0, 11, 30) || between(t, 14, 0, 17, 0)), gold);
    }

    private static boolean between(LocalTime t, int h1, int m1, int h2, int m2) {
        return !t.isBefore(LocalTime.of(h1, m1)) && t.isBefore(LocalTime.of(h2, m2));
    }
}
