package vn.ptit.workspacehub.common.outbox;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import vn.ptit.workspacehub.common.messaging.DomainEvent;
import vn.ptit.workspacehub.common.messaging.RabbitConfig;

/** Transactional Outbox (phia phat) va Idempotent Consumer (phia nhan). */
@Service
public class OutboxService {
    private final JdbcTemplate jdbc;
    private final ObjectMapper mapper;
    private final RabbitTemplate rabbit;

    public OutboxService(JdbcTemplate jdbc, ObjectMapper mapper, RabbitTemplate rabbit) {
        this.jdbc = jdbc;
        this.mapper = mapper;
        this.rabbit = rabbit;
    }

    /** Bat buoc goi trong transaction cua nghiep vu, de du lieu va su kien cung thanh cong hoac cung that bai. */
    @Transactional(propagation = Propagation.MANDATORY)
    public void add(String type, UUID aggregateId, Map<String, ?> data) {
        UUID eventId = UUID.randomUUID();
        try {
            String json = mapper.writeValueAsString(
                    new DomainEvent(eventId, type, aggregateId, mapper.valueToTree(data)));
            jdbc.update("INSERT INTO outbox_events(id, aggregate_id, event_type, payload) VALUES (?, ?, ?, ?::jsonb)",
                    eventId, aggregateId, type, json);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException(e);
        }
    }

    /** Worker nen. SKIP LOCKED de nhieu replica cung chay ma khong gui trung. */
    @Scheduled(fixedDelayString = "${wsh.outbox.delay-ms:300}")
    @Transactional
    public void relay() {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT id, event_type, payload::text AS payload FROM outbox_events WHERE published = FALSE "
                        + "ORDER BY created_at LIMIT 50 FOR UPDATE SKIP LOCKED");
        if (rows.isEmpty()) {
            return;
        }
        // Chi danh dau da gui khi broker xac nhan (publisher confirm): at-least-once
        rabbit.invoke(ops -> {
            rows.forEach(r -> ops.convertAndSend(RabbitConfig.EXCHANGE, (String) r.get("event_type"), r.get("payload")));
            ops.waitForConfirmsOrDie(5000);
            return null;
        });
        rows.forEach(r -> jdbc.update("UPDATE outbox_events SET published = TRUE WHERE id = ?", r.get("id")));
    }

    /** Tra ve false neu su kien da duoc xu ly truoc do. */
    @Transactional(propagation = Propagation.MANDATORY)
    public boolean firstTime(UUID eventId) {
        return jdbc.update("INSERT INTO processed_events(event_id) VALUES (?) ON CONFLICT DO NOTHING", eventId) == 1;
    }

    public DomainEvent read(String json) {
        try {
            return mapper.readValue(json, DomainEvent.class);
        } catch (JsonProcessingException e) {
            throw new IllegalArgumentException("Sự kiện không đọc được", e);
        }
    }
}
