package vn.ptit.workspacehub.booking.service;

import org.springframework.amqp.core.ExchangeTypes;
import org.springframework.amqp.rabbit.annotation.Argument;
import org.springframework.amqp.rabbit.annotation.Exchange;
import org.springframework.amqp.rabbit.annotation.Queue;
import org.springframework.amqp.rabbit.annotation.QueueBinding;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.stereotype.Component;
import vn.ptit.workspacehub.common.messaging.RabbitConfig;
import vn.ptit.workspacehub.common.outbox.OutboxService;

/** Saga choreography: Booking Service lang nghe ket qua thanh toan va hoan tien. */
@Component
public class BookingSaga {
    private final BookingStore store;
    private final OutboxService outbox;

    public BookingSaga(BookingStore store, OutboxService outbox) {
        this.store = store;
        this.outbox = outbox;
    }

    @RabbitListener(bindings = @QueueBinding(
            value = @Queue(name = "booking.queue", durable = "true",
                    arguments = @Argument(name = "x-dead-letter-exchange", value = RabbitConfig.DLX)),
            exchange = @Exchange(name = RabbitConfig.EXCHANGE, type = ExchangeTypes.TOPIC),
            key = "payment.*"))
    public void onPaymentEvent(String message) {
        store.onPaymentEvent(outbox.read(message));
    }
}
