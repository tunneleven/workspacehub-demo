package vn.ptit.workspacehub.notification;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.ExchangeTypes;
import org.springframework.amqp.rabbit.annotation.Argument;
import org.springframework.amqp.rabbit.annotation.Exchange;
import org.springframework.amqp.rabbit.annotation.Queue;
import org.springframework.amqp.rabbit.annotation.QueueBinding;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import vn.ptit.workspacehub.common.messaging.DomainEvent;
import vn.ptit.workspacehub.common.messaging.RabbitConfig;
import vn.ptit.workspacehub.notification.channel.NotificationChannel;
import vn.ptit.workspacehub.notification.domain.NotificationLog;
import vn.ptit.workspacehub.notification.domain.NotificationLogRepository;
import vn.ptit.workspacehub.notification.domain.ProcessedEvent;
import vn.ptit.workspacehub.notification.domain.ProcessedEventRepository;
import vn.ptit.workspacehub.notification.domain.Reminder;
import vn.ptit.workspacehub.notification.domain.ReminderRepository;

/** OBSERVER PATTERN: tu dang ky nghe su kien, Booking Service khong biet service nay ton tai. */
@Service
public class NotificationService {
    private static final Logger log = LoggerFactory.getLogger(NotificationService.class);
    private final NotificationLogRepository logs;
    private final ReminderRepository reminders;
    private final ProcessedEventRepository processed;
    private final List<NotificationChannel> channels;
    private final QrCodeGenerator qr;
    private final ObjectMapper mapper;

    public NotificationService(NotificationLogRepository logs, ReminderRepository reminders,
                               ProcessedEventRepository processed, List<NotificationChannel> channels,
                               QrCodeGenerator qr, ObjectMapper mapper) {
        this.logs = logs;
        this.reminders = reminders;
        this.processed = processed;
        this.channels = channels;
        this.qr = qr;
        this.mapper = mapper;
    }

    @RabbitListener(bindings = @QueueBinding(
            value = @Queue(name = "notification.queue", durable = "true",
                    arguments = @Argument(name = "x-dead-letter-exchange", value = RabbitConfig.DLX)),
            exchange = @Exchange(name = RabbitConfig.EXCHANGE, type = ExchangeTypes.TOPIC),
            key = {DomainEvent.BOOKING_CONFIRMED, DomainEvent.BOOKING_CANCELLED, DomainEvent.PAYMENT_REFUNDED}))
    public void onEvent(String message) throws JsonProcessingException {
        DomainEvent event = mapper.readValue(message, DomainEvent.class);
        String eventId = event.eventId().toString();
        if (processed.existsById(eventId)) {
            return;
        }
        JsonNode d = event.data();
        String bookingId = event.aggregateId().toString();
        String userId = d.path("userId").asText();
        String email = d.path("userEmail").asText(null);
        String code = d.path("bookingCode").asText();
        switch (event.type()) {
            case DomainEvent.BOOKING_CONFIRMED -> {
                notify(event.type(), bookingId, userId, email,
                        "Đặt chỗ " + code + " thành công. Dùng mã QR để check-in.", d.path("qrToken").asText());
                reminders.save(new Reminder(bookingId, userId, email, code,
                        Instant.parse(d.path("startTime").asText())));
            }
            case DomainEvent.BOOKING_CANCELLED -> {
                reminders.deleteById(bookingId);
                notify(event.type(), bookingId, userId, email,
                        "Đơn " + code + " đã đóng. Lý do: " + d.path("reason").asText(), null);
            }
            case DomainEvent.PAYMENT_REFUNDED -> notify(event.type(), bookingId, userId, email,
                    "Biên lai hoàn tiền " + d.path("refundAmount").decimalValue().toBigInteger() + "đ (mã "
                            + d.path("refundRef").asText() + ").", null);
            default -> { }
        }
        processed.save(new ProcessedEvent(eventId));
    }

    /** Nhac lich truoc 30 phut (FR-13). */
    @Scheduled(fixedDelay = 30000)
    public void sendReminders() {
        Instant now = Instant.now();
        for (Reminder r : reminders.findByStartTimeBefore(now.plus(Duration.ofMinutes(30)))) {
            reminders.deleteById(r.id());
            if (r.startTime().isAfter(now)) {
                notify("booking.reminder", r.id(), r.userId(), r.userEmail(),
                        "Nhắc lịch: đơn " + r.bookingCode() + " sắp bắt đầu trong 30 phút.", null);
            }
        }
    }

    private void notify(String event, String bookingId, String userId, String email, String message,
                        String qrToken) {
        byte[] image = qrToken == null ? null : qr.png(qrToken);
        for (NotificationChannel channel : channels) {
            String status = "SENT";
            try {
                channel.send(userId, email, "[WorkSpaceHub] " + event, message, image);
            } catch (RuntimeException e) {
                status = "FAILED"; // mot kenh loi khong lam mat thong bao o kenh khac
                log.warn("Kênh {} gửi lỗi: {}", channel.name(), e.toString());
            }
            logs.save(new NotificationLog(UUID.randomUUID().toString(), event, bookingId, userId, channel.name(),
                    message, qrToken, status, Instant.now()));
        }
    }
}
