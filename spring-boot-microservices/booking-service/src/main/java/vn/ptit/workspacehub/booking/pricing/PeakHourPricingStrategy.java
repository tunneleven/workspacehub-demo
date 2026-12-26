package vn.ptit.workspacehub.booking.pricing;

import java.math.BigDecimal;
import org.springframework.stereotype.Component;

@Component
public class PeakHourPricingStrategy implements PricingStrategy {
    @Override
    public boolean supports(PricingContext ctx) {
        return ctx.isPeakHour() && !ctx.isGoldMember();
    }

    @Override
    public BigDecimal calculate(BigDecimal baseHourlyRate, long durationMinutes) {
        return baseHourlyRate.multiply(PricingStrategy.hours(durationMinutes)).multiply(new BigDecimal("1.20"));
    }
}
