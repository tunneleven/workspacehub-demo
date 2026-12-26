package vn.ptit.workspacehub.booking.pricing;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;
import vn.ptit.workspacehub.common.web.ApiException;

class PricingTest {
    private static final BigDecimal RATE = new BigDecimal("150000");
    private static final Instant MONDAY_9H = Instant.parse("2027-01-04T02:00:00Z"); // 09:00 gio Viet Nam
    private final PricingService pricing = new PricingService(List.of(new StandardPricingStrategy(),
            new PeakHourPricingStrategy(), new GoldMemberPricingStrategy()));

    private PricingService.Quote quote(Instant start, boolean gold, String promo) {
        return pricing.quote(RATE, start, start.plus(Duration.ofHours(2)), gold, promo);
    }

    @Test
    void peakHourCosts20PercentMore() {
        assertEquals(new BigDecimal("360000"), quote(MONDAY_9H, false, null).totalAmount());
    }

    @Test
    void tc02_goldMemberGets15PercentOff() {
        PricingService.Quote q = quote(MONDAY_9H, true, null);
        assertEquals("GoldMemberPricingStrategy", q.strategy());
        assertEquals(new BigDecimal("255000"), q.totalAmount());
    }

    @Test
    void eveningAndWeekendUseStandardPrice() {
        assertEquals(new BigDecimal("300000"), quote(MONDAY_9H.plus(Duration.ofHours(9)), false, null).totalAmount());
        assertEquals(new BigDecimal("300000"), quote(MONDAY_9H.minus(Duration.ofDays(1)), false, null).totalAmount());
    }

    @Test
    void promoCode() {
        assertEquals(new BigDecimal("324000"), quote(MONDAY_9H, false, "welcome10").totalAmount());
        assertThrows(ApiException.class, () -> quote(MONDAY_9H, false, "SAI"));
    }

    @Test
    void refundPolicyBoundaries() {
        assertEquals(100, RefundPolicy.percentFor(Duration.ofHours(24)));
        assertEquals(50, RefundPolicy.percentFor(Duration.ofHours(24).minusSeconds(1)));
        assertEquals(50, RefundPolicy.percentFor(Duration.ofHours(2)));
        assertEquals(0, RefundPolicy.percentFor(Duration.ofHours(2).minusSeconds(1)));
    }
}
