package vn.ptit.workspacehub.notification.domain;

import org.springframework.data.annotation.Id;
import org.springframework.data.mongodb.core.mapping.Document;

/** Idempotency Key: su kien da xu ly thi bo qua khi RabbitMQ giao lai. */
@Document("processed_events")
public record ProcessedEvent(@Id String id) {}
