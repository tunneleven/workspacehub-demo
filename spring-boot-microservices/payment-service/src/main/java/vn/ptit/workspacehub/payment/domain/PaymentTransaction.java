package vn.ptit.workspacehub.payment.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;
import vn.ptit.workspacehub.payment.gateway.PaymentProvider;

@Entity
@Table(name = "payment_transactions")
public class PaymentTransaction {
    @Id
    private UUID id;
    private UUID bookingId;
    private UUID userId;
    private String userEmail;
    @Enumerated(EnumType.STRING)
    private PaymentProvider provider;
    private BigDecimal amount;
    @Enumerated(EnumType.STRING)
    private PaymentStatus status;
    private String providerRef;
    private String paymentUrl;
    private BigDecimal refundAmount = BigDecimal.ZERO;
    private Instant paidAt;
    @Version
    private Long version;

    protected PaymentTransaction() {}

    public PaymentTransaction(UUID bookingId, UUID userId, String userEmail, PaymentProvider provider,
                              BigDecimal amount, String providerRef, String paymentUrl) {
        this.id = UUID.randomUUID();
        this.bookingId = bookingId;
        this.userId = userId;
        this.userEmail = userEmail;
        this.provider = provider;
        this.amount = amount;
        this.providerRef = providerRef;
        this.paymentUrl = paymentUrl;
        this.status = PaymentStatus.PENDING;
    }

    public void markSucceeded(Instant at) {
        status = PaymentStatus.SUCCEEDED;
        paidAt = at;
    }

    public void markFailed() { status = PaymentStatus.FAILED; }

    public void markCancelled() { status = PaymentStatus.CANCELLED; }

    public void markRefunded(BigDecimal value) {
        status = PaymentStatus.REFUNDED;
        refundAmount = value;
    }

    public UUID getId() { return id; }
    public UUID getBookingId() { return bookingId; }
    public UUID getUserId() { return userId; }
    public String getUserEmail() { return userEmail; }
    public PaymentProvider getProvider() { return provider; }
    public BigDecimal getAmount() { return amount; }
    public PaymentStatus getStatus() { return status; }
    public String getProviderRef() { return providerRef; }
    public String getPaymentUrl() { return paymentUrl; }
    public BigDecimal getRefundAmount() { return refundAmount; }
    public Instant getPaidAt() { return paidAt; }
}
