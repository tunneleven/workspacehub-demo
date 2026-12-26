package vn.ptit.workspacehub.booking.service;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import vn.ptit.workspacehub.booking.client.SpaceCatalog;
import vn.ptit.workspacehub.booking.client.SpaceView;
import vn.ptit.workspacehub.booking.domain.Booking;
import vn.ptit.workspacehub.booking.domain.BookingRepository;
import vn.ptit.workspacehub.booking.pricing.PricingService;
import vn.ptit.workspacehub.booking.pricing.PricingService.Quote;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.common.web.ApiException;

@Service
public class BookingService {
    private static final Set<String> PROVIDERS = Set.of("VNPAY", "STRIPE", "MOMO");
    private static final Map<String, Integer> MAX_HOURS =
            Map.of("MEETING_ROOM", 12, "HOT_DESK", 24, "PRIVATE_OFFICE", 24 * 7);
    private final SpaceCatalog spaces;
    private final PricingService pricing;
    private final SlotLock slotLock;
    private final BookingStore store;
    private final BookingRepository bookings;

    public BookingService(SpaceCatalog spaces, PricingService pricing, SlotLock slotLock, BookingStore store,
                          BookingRepository bookings) {
        this.spaces = spaces;
        this.pricing = pricing;
        this.slotLock = slotLock;
        this.store = store;
        this.bookings = bookings;
    }

    public Quote quote(UUID spaceId, Instant start, Instant end, String promoCode, CurrentUser user) {
        SpaceView space = validate(spaceId, start, end);
        return pricing.quote(space.hourlyRate(), start, end, user.isGold(), promoCode);
    }

    public Booking create(UUID spaceId, Instant start, Instant end, String provider, String promoCode,
                          CurrentUser user) {
        String gateway = provider == null ? "VNPAY" : provider.toUpperCase(Locale.ROOT);
        if (!PROVIDERS.contains(gateway)) {
            throw ApiException.badRequest("Chưa hỗ trợ cổng thanh toán: " + provider);
        }
        Quote quote = quote(spaceId, start, end, promoCode, user);

        SlotLock.Handle lock = slotLock.tryLock(spaceId, start, end);
        if (!lock.acquired()) {
            throw new ApiException(HttpStatus.CONFLICT, "Chỗ này đang được người khác giữ (Redis Lock).",
                    "REDIS_LOCK");
        }
        try {
            return store.create(new Booking(user.id(), user.email(), spaceId, start, end, quote.totalAmount(),
                    quote.strategy(), gateway, store.now()));
        } catch (DataIntegrityViolationException e) {
            throw new ApiException(HttpStatus.CONFLICT, "Phòng đã có đơn trùng khung giờ (ràng buộc CSDL).",
                    "DB_EXCLUSION");
        } finally {
            slotLock.unlock(lock); // nha sau khi transaction da commit
        }
    }

    public List<Booking> list(CurrentUser user) {
        return user.isStaff() ? bookings.findTop200ByOrderByCreatedAtDesc()
                : bookings.findTop200ByUserIdOrderByCreatedAtDesc(user.id());
    }

    /** BR-01: boi so 30 phut, toi thieu 30 phut, Meeting Room toi da 12 gio. */
    private SpaceView validate(UUID spaceId, Instant start, Instant end) {
        if (spaceId == null || start == null || end == null) {
            throw ApiException.badRequest("Thiếu spaceId, startTime hoặc endTime.");
        }
        if (!end.isAfter(start)) {
            throw ApiException.badRequest("endTime phải sau startTime.");
        }
        if (start.toEpochMilli() % 1_800_000 != 0 || end.toEpochMilli() % 1_800_000 != 0) {
            throw ApiException.badRequest("Khung giờ phải theo bội số 30 phút.");
        }
        if (!start.isAfter(store.now())) {
            throw ApiException.badRequest("Không thể đặt chỗ trong quá khứ.");
        }
        SpaceView space = spaces.get(spaceId);
        if (!"ACTIVE".equals(space.status())) {
            throw ApiException.badRequest("Không gian đang ngừng phục vụ.");
        }
        int maxHours = MAX_HOURS.getOrDefault(space.spaceType(), 12);
        if (Duration.between(start, end).compareTo(Duration.ofHours(maxHours)) > 0) {
            throw ApiException.badRequest(space.spaceType() + " chỉ được đặt tối đa " + maxHours + " giờ mỗi đơn.");
        }
        return space;
    }
}
