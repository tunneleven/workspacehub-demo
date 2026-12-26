package vn.ptit.workspacehub.payment.gateway;

import java.math.BigDecimal;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class StripeGateway extends AbstractPaymentGateway {
    public StripeGateway(@Value("${wsh.payment.stripe-secret:stripe-sandbox-secret}") String secret) {
        super(secret);
    }

    @Override
    public PaymentProvider getProvider() { return PaymentProvider.STRIPE; }

    @Override
    public PaymentInitResult initiatePayment(UUID bookingId, BigDecimal amount) {
        String ref = newRef("pi_");
        return new PaymentInitResult(ref, "https://checkout.stripe.com/c/pay/" + ref);
    }

    @Override
    public RefundResult refund(String providerRef, BigDecimal refundAmount) {
        return new RefundResult("re_" + providerRef);
    }
}
