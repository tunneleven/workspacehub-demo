package vn.ptit.workspacehub.payment.gateway;

import java.math.BigDecimal;
import java.util.UUID;

/** Giao dien chung cho moi cong thanh toan. */
public interface PaymentGateway {
    PaymentProvider getProvider();

    PaymentInitResult initiatePayment(UUID bookingId, BigDecimal amount);

    RefundResult refund(String providerRef, BigDecimal refundAmount);

    String sign(String rawBody);

    boolean verify(String rawBody, String signature);

    record PaymentInitResult(String providerRef, String paymentUrl) {}

    record RefundResult(String refundRef) {}
}
