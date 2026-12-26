package vn.ptit.workspacehub.common.messaging;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.UUID;

/** Phong bi su kien tren RabbitMQ. eventId dung lam Idempotency Key o Consumer. */
public record DomainEvent(UUID eventId, String type, UUID aggregateId, JsonNode data) {
    public static final String BOOKING_CREATED = "booking.created";
    public static final String BOOKING_CONFIRMED = "booking.confirmed";
    public static final String BOOKING_CANCELLED = "booking.cancelled";
    public static final String PAYMENT_SUCCEEDED = "payment.succeeded";
    public static final String PAYMENT_FAILED = "payment.failed";
    public static final String PAYMENT_REFUNDED = "payment.refunded";
}
