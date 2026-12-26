package vn.ptit.workspacehub.space.client;

import io.github.resilience4j.circuitbreaker.annotation.CircuitBreaker;
import io.github.resilience4j.retry.annotation.Retry;
import java.time.Instant;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

@Component
public class AvailabilityClient {
    private static final Logger log = LoggerFactory.getLogger(AvailabilityClient.class);
    private final BookingClient booking;

    public AvailabilityClient(BookingClient booking) {
        this.booking = booking;
    }

    /** Thu lai toi da 2 lan; Booking Service van loi thi tra rong de luong tim kiem khong sap theo. */
    @Retry(name = "booking", fallbackMethod = "unknown")
    @CircuitBreaker(name = "booking")
    public Optional<Set<UUID>> busySpaceIds(Instant start, Instant end) {
        return Optional.of(booking.busySpaceIds(start.toString(), end.toString()));
    }

    Optional<Set<UUID>> unknown(Instant start, Instant end, Throwable cause) {
        log.warn("Booking Service không phản hồi, trả danh mục không kèm lịch trống: {}", cause.toString());
        return Optional.empty();
    }
}
