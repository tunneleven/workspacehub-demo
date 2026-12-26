package vn.ptit.workspacehub.booking.service;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.stereotype.Service;
import vn.ptit.workspacehub.booking.client.SpaceClient;
import vn.ptit.workspacehub.booking.client.SpaceView;
import vn.ptit.workspacehub.booking.domain.Booking;
import vn.ptit.workspacehub.booking.domain.BookingRepository;
import vn.ptit.workspacehub.booking.domain.BookingStatus;

/** FR-14: ty le lap day va doanh thu theo chi nhanh, loai phong. */
@Service
public class ReportService {
    private static final double OPEN_HOURS_PER_DAY = 15; // 07:00-22:00
    private static final Set<BookingStatus> OCCUPYING =
            Set.of(BookingStatus.CONFIRMED, BookingStatus.CHECKED_IN, BookingStatus.COMPLETED);
    private final BookingRepository bookings;
    private final SpaceClient spaces;

    public ReportService(BookingRepository bookings, SpaceClient spaces) {
        this.bookings = bookings;
        this.spaces = spaces;
    }

    public record Row(String branchName, String spaceType, long bookings, double bookedHours, double occupancyRate,
                      BigDecimal revenue) {}

    public List<Row> occupancy(Instant from, Instant to) {
        double days = Math.max(Duration.between(from, to).toHours() / 24.0, 1);
        Map<UUID, List<Booking>> paid = bookings.findPaidBetween(from, to).stream()
                .collect(Collectors.groupingBy(Booking::getSpaceId));
        Map<String, List<SpaceView>> groups = spaces.all().stream()
                .collect(Collectors.groupingBy(s -> s.branchName() + "|" + s.spaceType(), TreeMap::new,
                        Collectors.toList()));
        List<Row> rows = new ArrayList<>();
        for (List<SpaceView> group : groups.values()) {
            List<Booking> all = group.stream().flatMap(s -> paid.getOrDefault(s.id(), List.of()).stream()).toList();
            List<Booking> used = all.stream().filter(b -> OCCUPYING.contains(b.getStatus())).toList();
            double hours = used.stream()
                    .mapToDouble(b -> Duration.between(b.getStartTime(), b.getEndTime()).toMinutes() / 60.0).sum();
            BigDecimal revenue = all.stream().map(b -> b.getTotalAmount().subtract(b.getRefundAmount()))
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            double rate = Math.round(10000 * hours / (group.size() * OPEN_HOURS_PER_DAY * days)) / 100.0;
            rows.add(new Row(group.get(0).branchName(), group.get(0).spaceType(), used.size(), hours, rate, revenue));
        }
        return rows;
    }
}
