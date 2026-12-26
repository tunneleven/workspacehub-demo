package vn.ptit.workspacehub.notification.domain;

import java.time.Instant;
import org.springframework.data.annotation.Id;
import org.springframework.data.mongodb.core.mapping.Document;

/** Lich nhac truoc 30 phut, id chinh la bookingId. */
@Document("reminders")
public record Reminder(@Id String id, String userId, String userEmail, String bookingCode, Instant startTime) {}
