package vn.ptit.workspacehub.booking.pricing;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.springframework.stereotype.Service;
import vn.ptit.workspacehub.common.web.ApiException;

@Service
public class PricingService {
    private static final Map<String, Integer> PROMO_CODES = Map.of("WELCOME10", 10, "PTIT20", 20);
    private final List<PricingStrategy> strategies;

    /** Spring tu gom moi bean PricingStrategy vao danh sach. */
    public PricingService(List<PricingStrategy> strategies) {
        this.strategies = strategies;
    }

    public record Quote(String strategy, boolean peakHour, boolean goldMember, int promoDiscountPct,
                        BigDecimal subtotal, BigDecimal totalAmount) {}

    public Quote quote(BigDecimal hourlyRate, Instant start, Instant end, boolean gold, String promoCode) {
        PricingContext ctx = PricingContext.of(start, gold);
        PricingStrategy strategy = strategies.stream().filter(s -> s.supports(ctx)).findFirst()
                .orElseThrow(() -> new IllegalStateException("Không có chiến lược giá phù hợp"));
        BigDecimal subtotal = strategy.calculate(hourlyRate, Duration.between(start, end).toMinutes());
        int pct = 0;
        if (promoCode != null && !promoCode.isBlank()) {
            Integer found = PROMO_CODES.get(promoCode.trim().toUpperCase(Locale.ROOT));
            if (found == null) {
                throw ApiException.badRequest("Mã khuyến mãi không hợp lệ.");
            }
            pct = found;
        }
        BigDecimal total = subtotal.multiply(BigDecimal.valueOf(100 - pct))
                .divide(BigDecimal.valueOf(100), 0, RoundingMode.HALF_UP);
        return new Quote(strategy.getClass().getSimpleName(), ctx.isPeakHour(), ctx.isGoldMember(), pct,
                subtotal.setScale(0, RoundingMode.HALF_UP), total);
    }
}
