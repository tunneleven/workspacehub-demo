package vn.ptit.workspacehub.notification.domain;

import java.time.Instant;
import org.springframework.data.annotation.Id;
import org.springframework.data.mongodb.core.mapping.Document;

/** Tai lieu trong collection notification_logs. */
@Document("notification_logs")
public record NotificationLog(@Id String id, String event, String bookingId, String userId, String channel,
                              String message, String qrPayload, String deliveryStatus, Instant sentAt) {}
