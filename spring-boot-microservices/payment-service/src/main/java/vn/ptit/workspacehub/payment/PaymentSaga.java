package vn.ptit.workspacehub.payment;

import org.springframework.amqp.core.ExchangeTypes;
import org.springframework.amqp.rabbit.annotation.Argument;
import org.springframework.amqp.rabbit.annotation.Exchange;
import org.springframework.amqp.rabbit.annotation.Queue;
import org.springframework.amqp.rabbit.annotation.QueueBinding;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.stereotype.Component;
import vn.ptit.workspacehub.common.messaging.DomainEvent;
import vn.ptit.workspacehub.common.messaging.RabbitConfig;
import vn.ptit.workspacehub.common.outbox.OutboxService;

@Component
public class PaymentSaga {
    private final PaymentService payments;
    private final OutboxService outbox;

    public PaymentSaga(PaymentService payments, OutboxService outbox) {
        this.payments = payments;
        this.outbox = outbox;
    }

    @RabbitListener(bindings = @QueueBinding(
            value = @Queue(name = "payment.queue", durable = "true",
                    arguments = @Argument(name = "x-dead-letter-exchange", value = RabbitConfig.DLX)),
            exchange = @Exchange(name = RabbitConfig.EXCHANGE, type = ExchangeTypes.TOPIC),
            key = {DomainEvent.BOOKING_CREATED, DomainEvent.BOOKING_CANCELLED}))
    public void onBookingEvent(String message) {
        payments.onBookingEvent(outbox.read(message));
    }
}
