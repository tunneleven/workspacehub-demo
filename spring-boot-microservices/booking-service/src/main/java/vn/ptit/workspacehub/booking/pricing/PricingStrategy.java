package vn.ptit.workspacehub.booking.pricing;

import java.math.BigDecimal;
import java.math.RoundingMode;

/** STRATEGY PATTERN: moi cong thuc gia la mot lop, them chinh sach moi khong sua lop cu (OCP). */
public interface PricingStrategy {
    boolean supports(PricingContext ctx);

    BigDecimal calculate(BigDecimal baseHourlyRate, long durationMinutes);

    static BigDecimal hours(long minutes) {
        return BigDecimal.valueOf(minutes).divide(BigDecimal.valueOf(60), 2, RoundingMode.HALF_UP);
    }
}
