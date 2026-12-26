package vn.ptit.workspacehub.booking.web;

import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import vn.ptit.workspacehub.booking.domain.BookingRepository;
import vn.ptit.workspacehub.booking.pricing.PricingService.Quote;
import vn.ptit.workspacehub.booking.service.BookingService;
import vn.ptit.workspacehub.booking.service.BookingStore;
import vn.ptit.workspacehub.booking.service.ReportService;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.common.web.ApiException;

@RestController
public class BookingController {
    private final BookingService service;
    private final BookingStore store;
    private final ReportService reports;
    private final BookingRepository bookings;

    public BookingController(BookingService service, BookingStore store, ReportService reports,
                             BookingRepository bookings) {
        this.service = service;
        this.store = store;
        this.reports = reports;
        this.bookings = bookings;
    }

    public record CreateRequest(UUID spaceId, OffsetDateTime startTime, OffsetDateTime endTime,
                                String paymentProvider, String promoCode) {}

    public record CheckInRequest(String qrToken) {}

    public record CancelRequest(String reason) {}

    @GetMapping("/api/v1/bookings/quote")
    public Quote quote(@RequestParam("spaceId") UUID spaceId,
                       @RequestParam("startTime") @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime start,
                       @RequestParam("endTime") @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime end,
                       @RequestParam(name = "promoCode", required = false) String promoCode,
                       @AuthenticationPrincipal CurrentUser user) {
        return service.quote(spaceId, start.toInstant(), end.toInstant(), promoCode, user);
    }

    @PostMapping("/api/v1/bookings")
    @ResponseStatus(HttpStatus.CREATED)
    public BookingResponse create(@RequestBody CreateRequest r, @AuthenticationPrincipal CurrentUser user) {
        return BookingResponse.of(service.create(r.spaceId(), instant(r.startTime()), instant(r.endTime()),
                r.paymentProvider(), r.promoCode(), user));
    }

    @GetMapping("/api/v1/bookings")
    public List<BookingResponse> list(@AuthenticationPrincipal CurrentUser user) {
        return service.list(user).stream().map(BookingResponse::of).toList();
    }

    @GetMapping("/api/v1/bookings/{id}")
    public BookingResponse get(@PathVariable("id") UUID id, @AuthenticationPrincipal CurrentUser user) {
        return BookingResponse.of(store.get(id, user));
    }

    @PostMapping("/api/v1/bookings/{id}/checkin")
    public BookingResponse checkIn(@PathVariable("id") UUID id, @RequestBody CheckInRequest r,
                                   @AuthenticationPrincipal CurrentUser user) {
        return BookingResponse.of(store.checkIn(id, r.qrToken(), user));
    }

    @PostMapping("/api/v1/bookings/{id}/cancel")
    public BookingResponse cancel(@PathVariable("id") UUID id, @RequestBody(required = false) CancelRequest r,
                                  @AuthenticationPrincipal CurrentUser user) {
        return BookingResponse.of(store.cancel(id, r == null ? null : r.reason(), user));
    }

    @GetMapping("/api/v1/reports/occupancy")
    @PreAuthorize("hasAnyRole('SPACE_MANAGER','ADMIN')")
    public List<ReportService.Row> occupancy(
            @RequestParam(name = "from", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime from,
            @RequestParam(name = "to", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime to) {
        Instant start = from == null ? Instant.now() : from.toInstant();
        Instant end = to == null ? start.plus(Duration.ofDays(7)) : to.toInstant();
        if (!end.isAfter(start)) {
            throw ApiException.badRequest("to phải sau from.");
        }
        return reports.occupancy(start, end);
    }

    /** API noi bo cho Space Service, Gateway khong dinh tuyen /internal. */
    @GetMapping("/internal/bookings/busy")
    public Set<UUID> busy(@RequestParam("startTime") String start, @RequestParam("endTime") String end) {
        return bookings.findBusySpaceIds(Instant.parse(start), Instant.parse(end));
    }

    private static Instant instant(OffsetDateTime t) {
        return t == null ? null : t.toInstant();
    }
}
