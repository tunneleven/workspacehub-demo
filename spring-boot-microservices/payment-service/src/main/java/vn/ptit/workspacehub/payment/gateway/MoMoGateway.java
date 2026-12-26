package vn.ptit.workspacehub.payment.gateway;

import java.math.BigDecimal;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** Vi du mo rong: them cong moi chi can them mot lop, factory khong phai sua. */
@Component
public class MoMoGateway extends AbstractPaymentGateway {
    public MoMoGateway(@Value("${wsh.payment.momo-secret:momo-sandbox-secret}") String secret) {
        super(secret);
    }

    @Override
    public PaymentProvider getProvider() { return PaymentProvider.MOMO; }

    @Override
    public PaymentInitResult initiatePayment(UUID bookingId, BigDecimal amount) {
        String ref = newRef("MOMO");
        return new PaymentInitResult(ref, "https://test-payment.momo.vn/pay/" + ref);
    }

    @Override
    public RefundResult refund(String providerRef, BigDecimal refundAmount) {
        return new RefundResult("MOMO-RF-" + providerRef);
    }
}
