package vn.ptit.workspacehub.booking.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.Locale;
import java.util.UUID;

/** Aggregate Root. Moi thay doi trang thai deu uy quyen cho BookingState hien tai. */
@Entity
@Table(name = "bookings")
public class Booking {
    public static final ZoneId VN = ZoneId.of("Asia/Ho_Chi_Minh");

    @Id
    private UUID id;
    private String bookingCode;
    private UUID userId;
    private String userEmail;
    private UUID spaceId;
    private Instant startTime;
    private Instant endTime;
    private BigDecimal totalAmount;
    @Enumerated(EnumType.STRING)
    private BookingStatus status;
    private String qrToken;
    private String pricingStrategy;
    private String paymentProvider;
    private int refundPct;
    private BigDecimal refundAmount = BigDecimal.ZERO;
    private String cancelReason;
    private Instant createdAt;
    /** Lop 3 chong dat trung: Optimistic Locking. */
    @Version
    private Long version;

    protected Booking() {}

    public Booking(UUID userId, String userEmail, UUID spaceId, Instant startTime, Instant endTime,
                   BigDecimal totalAmount, String pricingStrategy, String paymentProvider, Instant now) {
        this.id = UUID.randomUUID();
        this.bookingCode = "WSH-" + DateTimeFormatter.ofPattern("yyyyMMdd").withZone(VN).format(startTime)
                + "-" + randomHex(6);
        this.userId = userId;
        this.userEmail = userEmail;
        this.spaceId = spaceId;
        this.startTime = startTime;
        this.endTime = endTime;
        this.totalAmount = totalAmount;
        this.pricingStrategy = pricingStrategy;
        this.paymentProvider = paymentProvider;
        this.status = BookingStatus.PENDING_HOLD;
        this.createdAt = now;
    }

    public void confirm() { status.state().confirm(this); }
    public void checkIn(String token, Instant now) { status.state().checkIn(this, token, now); }
    public void cancel(String reason, int refundPercent) { status.state().cancel(this, reason, refundPercent); }
    public void expire(String reason) { status.state().expire(this, reason); }
    public void complete() { status.state().complete(this); }
    public void refund() { status.state().refund(this); }

    // ----- chi cac lop BookingState cung package duoc goi
    void transitionTo(BookingStatus next) { this.status = next; }

    void generateQrToken() { this.qrToken = "QR-" + bookingCode + "-" + randomHex(12); }

    void close(BookingStatus next, String reason, int refundPercent) {
        this.status = next;
        this.cancelReason = reason;
        this.refundPct = refundPercent;
        this.refundAmount = totalAmount.multiply(BigDecimal.valueOf(refundPercent))
                .divide(BigDecimal.valueOf(100), 2, RoundingMode.HALF_UP);
    }

    private static String randomHex(int length) {
        return UUID.randomUUID().toString().replace("-", "").substring(20, 20 + length).toUpperCase(Locale.ROOT);
    }

    public UUID getId() { return id; }
    public String getBookingCode() { return bookingCode; }
    public UUID getUserId() { return userId; }
    public String getUserEmail() { return userEmail; }
    public UUID getSpaceId() { return spaceId; }
    public Instant getStartTime() { return startTime; }
    public Instant getEndTime() { return endTime; }
    public BigDecimal getTotalAmount() { return totalAmount; }
    public BookingStatus getStatus() { return status; }
    public String getQrToken() { return qrToken; }
    public String getPricingStrategy() { return pricingStrategy; }
    public String getPaymentProvider() { return paymentProvider; }
    public int getRefundPct() { return refundPct; }
    public BigDecimal getRefundAmount() { return refundAmount; }
    public String getCancelReason() { return cancelReason; }
    public Instant getCreatedAt() { return createdAt; }
    public Long getVersion() { return version; }
}
