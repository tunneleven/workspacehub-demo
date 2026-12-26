package vn.ptit.workspacehub.booking.domain;

import java.time.Instant;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface BookingRepository extends JpaRepository<Booking, UUID> {
    List<Booking> findTop200ByOrderByCreatedAtDesc();

    List<Booking> findTop200ByUserIdOrderByCreatedAtDesc(UUID userId);

    List<Booking> findTop100ByStatusAndCreatedAtBefore(BookingStatus status, Instant limit);

    List<Booking> findTop100ByStatusAndStartTimeBefore(BookingStatus status, Instant limit);

    List<Booking> findTop100ByStatusAndEndTimeBefore(BookingStatus status, Instant limit);

    @Query("select distinct b.spaceId from Booking b where b.status in "
            + "(vn.ptit.workspacehub.booking.domain.BookingStatus.PENDING_HOLD, "
            + "vn.ptit.workspacehub.booking.domain.BookingStatus.CONFIRMED, "
            + "vn.ptit.workspacehub.booking.domain.BookingStatus.CHECKED_IN) "
            + "and b.startTime < :end and b.endTime > :start")
    Set<UUID> findBusySpaceIds(@Param("start") Instant start, @Param("end") Instant end);

    /** Don da tung thanh toan (co QR) giao voi khoang bao cao. */
    @Query("select b from Booking b where b.qrToken is not null and b.startTime < :end and b.endTime > :start")
    List<Booking> findPaidBetween(@Param("start") Instant start, @Param("end") Instant end);
}
