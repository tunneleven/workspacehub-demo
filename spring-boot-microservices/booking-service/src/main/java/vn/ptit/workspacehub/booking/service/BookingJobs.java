package vn.ptit.workspacehub.booking.service;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.OptimisticLockingFailureException;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import vn.ptit.workspacehub.booking.domain.Booking;
import vn.ptit.workspacehub.booking.domain.BookingRepository;
import vn.ptit.workspacehub.booking.domain.BookingStatus;

/** Job nen: het han giu cho (BR-02), no-show (BR-05), tu hoan tat khi het gio. */
@Component
public class BookingJobs {
    private static final Logger log = LoggerFactory.getLogger(BookingJobs.class);
    private final BookingRepository bookings;
    private final BookingStore store;
    private final Duration hold;
    private final Duration noShow;

    public BookingJobs(BookingRepository bookings, BookingStore store,
                       @Value("${wsh.booking.hold-minutes:10}") long holdMinutes,
                       @Value("${wsh.booking.no-show-minutes:15}") long noShowMinutes) {
        this.bookings = bookings;
        this.store = store;
        this.hold = Duration.ofMinutes(holdMinutes);
        this.noShow = Duration.ofMinutes(noShowMinutes);
    }

    @Scheduled(fixedDelay = 5000)
    public void sweep() {
        Instant now = store.now();
        each(bookings.findTop100ByStatusAndCreatedAtBefore(BookingStatus.PENDING_HOLD, now.minus(hold)),
                b -> store.expire(b.getId(), BookingStatus.PENDING_HOLD, "Quá 10 phút chưa thanh toán"));
        each(bookings.findTop100ByStatusAndStartTimeBefore(BookingStatus.CONFIRMED, now.minus(noShow)),
                b -> store.expire(b.getId(), BookingStatus.CONFIRMED, "No-show quá 15 phút"));
        each(bookings.findTop100ByStatusAndEndTimeBefore(BookingStatus.CHECKED_IN, now),
                b -> store.complete(b.getId()));
    }

    private static void each(List<Booking> list, java.util.function.Consumer<Booking> action) {
        for (Booking b : list) {
            try {
                action.accept(b);
            } catch (OptimisticLockingFailureException e) {
                log.debug("Đơn {} đã được replica khác xử lý", b.getBookingCode());
            }
        }
    }
}
