package vn.ptit.workspacehub.booking.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataIntegrityViolationException;
import vn.ptit.workspacehub.booking.client.SpaceCatalog;
import vn.ptit.workspacehub.booking.client.SpaceView;
import vn.ptit.workspacehub.booking.domain.BookingRepository;
import vn.ptit.workspacehub.booking.pricing.PeakHourPricingStrategy;
import vn.ptit.workspacehub.booking.pricing.PricingService;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.common.web.ApiException;

/** Mockito: kiem tra 2 lop chan dat trung tra dung ma loi va luon nha khoa. */
class BookingServiceTest {
    private static final Instant START = Instant.parse("2027-01-04T02:00:00Z");
    private static final Instant END = START.plus(Duration.ofHours(2));
    private static final UUID SPACE = UUID.randomUUID();
    private static final CurrentUser USER = new CurrentUser(UUID.randomUUID(), "a@wsh.vn", "MEMBER", "STANDARD");
    private final SlotLock lock = mock(SlotLock.class);
    private final BookingStore store = mock(BookingStore.class);
    private final SpaceCatalog spaces = mock(SpaceCatalog.class);
    private BookingService service;

    @BeforeEach
    void setUp() {
        service = new BookingService(spaces, new PricingService(List.of(new PeakHourPricingStrategy())), lock, store,
                mock(BookingRepository.class));
        when(store.now()).thenReturn(START.minus(Duration.ofDays(2)));
        when(spaces.get(SPACE)).thenReturn(
                new SpaceView(SPACE, "HN", "SP-A1", "MEETING_ROOM", new BigDecimal("150000"), "ACTIVE"));
    }

    @Test
    void redisLockHeldReturns409() {
        when(lock.tryLock(SPACE, START, END)).thenReturn(new SlotLock.Handle(false, "t", List.of()));
        ApiException e = assertThrows(ApiException.class,
                () -> service.create(SPACE, START, END, "VNPAY", null, USER));
        assertEquals("REDIS_LOCK", e.getBlockedBy());
        verify(store, never()).create(any());
    }

    @Test
    void exclusionConstraintReturns409AndReleasesLock() {
        SlotLock.Handle handle = new SlotLock.Handle(true, "t", List.of("k"));
        when(lock.tryLock(SPACE, START, END)).thenReturn(handle);
        when(store.create(any())).thenThrow(new DataIntegrityViolationException("no_double_booking"));
        ApiException e = assertThrows(ApiException.class,
                () -> service.create(SPACE, START, END, "VNPAY", null, USER));
        assertEquals("DB_EXCLUSION", e.getBlockedBy());
        verify(lock).unlock(handle);
    }

    @Test
    void meetingRoomIsLimitedTo12Hours() {
        assertThrows(ApiException.class,
                () -> service.create(SPACE, START, START.plus(Duration.ofHours(13)), "VNPAY", null, USER));
    }
}
