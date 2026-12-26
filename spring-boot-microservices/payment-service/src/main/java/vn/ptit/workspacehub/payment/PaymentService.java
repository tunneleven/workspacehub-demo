package vn.ptit.workspacehub.payment;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.ptit.workspacehub.common.messaging.DomainEvent;
import vn.ptit.workspacehub.common.outbox.OutboxService;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.common.web.ApiException;
import vn.ptit.workspacehub.payment.domain.PaymentRepository;
import vn.ptit.workspacehub.payment.domain.PaymentStatus;
import vn.ptit.workspacehub.payment.domain.PaymentTransaction;
import vn.ptit.workspacehub.payment.gateway.PaymentGateway;
import vn.ptit.workspacehub.payment.gateway.PaymentGatewayFactory;

@Service
public class PaymentService {
    private final PaymentRepository payments;
    private final PaymentGatewayFactory factory;
    private final OutboxService outbox;
    private final ObjectMapper mapper;

    public PaymentService(PaymentRepository payments, PaymentGatewayFactory factory, OutboxService outbox,
                          ObjectMapper mapper) {
        this.payments = payments;
        this.factory = factory;
        this.outbox = outbox;
        this.mapper = mapper;
    }

    /** Phan ung cua Payment Service trong Saga. */
    @Transactional
    public void onBookingEvent(DomainEvent event) {
        if (!outbox.firstTime(event.eventId())) {
            return;
        }
        JsonNode d = event.data();
        PaymentTransaction p = payments.findByBookingId(event.aggregateId()).orElse(null);
        if (DomainEvent.BOOKING_CREATED.equals(event.type()) && p == null) {
            PaymentGateway gateway = factory.getGateway(d.get("provider").asText());
            BigDecimal amount = d.get("amount").decimalValue();
            PaymentGateway.PaymentInitResult init = gateway.initiatePayment(event.aggregateId(), amount);
            payments.save(new PaymentTransaction(event.aggregateId(), UUID.fromString(d.get("userId").asText()),
                    d.path("userEmail").asText(null), gateway.getProvider(), amount, init.providerRef(),
                    init.paymentUrl()));
        } else if (DomainEvent.BOOKING_CANCELLED.equals(event.type()) && p != null) {
            BigDecimal refund = d.get("refundAmount").decimalValue();
            if (p.getStatus() == PaymentStatus.PENDING) {
                p.markCancelled();
            } else if (p.getStatus() == PaymentStatus.SUCCEEDED && refund.signum() > 0) {
                refund(p, refund);
            }
        }
    }

    /** Cong thanh toan goi vao. Phai ky dung HMAC; goi lai nhieu lan khong doi ket qua. */
    @Transactional
    public PaymentTransaction handleWebhook(String provider, String rawBody, String signature) {
        PaymentGateway gateway;
        try {
            gateway = factory.getGateway(provider);
        } catch (UnsupportedOperationException e) {
            throw ApiException.badRequest(e.getMessage());
        }
        if (!gateway.verify(rawBody, signature)) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Chữ ký HMAC của webhook không hợp lệ.");
        }
        JsonNode body;
        UUID bookingId;
        try {
            body = mapper.readTree(rawBody);
            bookingId = UUID.fromString(body.path("bookingId").asText());
        } catch (JsonProcessingException | IllegalArgumentException e) {
            throw ApiException.badRequest("Nội dung webhook không hợp lệ.");
        }
        PaymentTransaction p = payments.findByBookingId(bookingId)
                .filter(t -> t.getProvider() == gateway.getProvider()
                        && t.getProviderRef().equals(body.path("providerRef").asText()))
                .orElseThrow(() -> ApiException.notFound("Không tìm thấy giao dịch khớp với webhook."));
        boolean success = body.path("success").asBoolean(false);
        if (p.getStatus() == PaymentStatus.PENDING) {
            if (success) {
                p.markSucceeded(Instant.now());
            } else {
                p.markFailed();
            }
            outbox.add(success ? DomainEvent.PAYMENT_SUCCEEDED : DomainEvent.PAYMENT_FAILED, bookingId, payload(p));
        } else if (p.getStatus() == PaymentStatus.CANCELLED && success) {
            p.markSucceeded(Instant.now());
            refund(p, p.getAmount()); // tra tien sau khi don da huy: hoan lai toan bo
        }
        return payments.save(p);
    }

    /** Dong vai cong thanh toan sandbox: ky payload roi di qua dung luong webhook. */
    @Transactional
    public PaymentTransaction sandbox(UUID bookingId, boolean success, CurrentUser user) {
        PaymentTransaction p = get(bookingId, user);
        String raw = "{\"bookingId\":\"" + bookingId + "\",\"providerRef\":\"" + p.getProviderRef()
                + "\",\"success\":" + success + "}";
        return handleWebhook(p.getProvider().name(), raw, factory.getGateway(p.getProvider()).sign(raw));
    }

    public PaymentTransaction get(UUID bookingId, CurrentUser user) {
        PaymentTransaction p = payments.findByBookingId(bookingId)
                .orElseThrow(() -> ApiException.notFound("Giao dịch chưa được khởi tạo, thử lại sau giây lát."));
        if (!p.getUserId().equals(user.id()) && !user.isStaff()) {
            throw ApiException.forbidden("Giao dịch này không thuộc về bạn.");
        }
        return p;
    }

    private void refund(PaymentTransaction p, BigDecimal amount) {
        String refundRef = factory.getGateway(p.getProvider()).refund(p.getProviderRef(), amount).refundRef();
        p.markRefunded(amount);
        Map<String, Object> data = payload(p);
        data.put("refundAmount", amount);
        data.put("refundRef", refundRef);
        outbox.add(DomainEvent.PAYMENT_REFUNDED, p.getBookingId(), data);
    }

    private static Map<String, Object> payload(PaymentTransaction p) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("bookingId", p.getBookingId());
        m.put("userId", p.getUserId());
        m.put("userEmail", p.getUserEmail());
        m.put("provider", p.getProvider().name());
        m.put("providerRef", p.getProviderRef());
        return m;
    }
}
