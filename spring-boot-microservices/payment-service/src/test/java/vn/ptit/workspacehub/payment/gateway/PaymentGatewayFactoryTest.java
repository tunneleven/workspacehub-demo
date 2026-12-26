package vn.ptit.workspacehub.payment.gateway;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.math.BigDecimal;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class PaymentGatewayFactoryTest {
    private final PaymentGatewayFactory factory =
            new PaymentGatewayFactory(List.of(new VNPayGateway("a"), new StripeGateway("b")));

    @Test
    void returnsGatewayByProvider() {
        assertInstanceOf(VNPayGateway.class, factory.getGateway(PaymentProvider.VNPAY));
        assertInstanceOf(StripeGateway.class, factory.getGateway("stripe"));
    }

    @Test
    void unsupportedProviderIsRejected() {
        assertThrows(UnsupportedOperationException.class, () -> factory.getGateway(PaymentProvider.MOMO));
        assertThrows(UnsupportedOperationException.class, () -> factory.getGateway("ZALOPAY"));
    }

    @Test
    void addingNewGatewayNeedsNoFactoryChange() {
        PaymentGatewayFactory extended = new PaymentGatewayFactory(List.of(new MoMoGateway("c")));
        assertEquals(PaymentProvider.MOMO, extended.getGateway("MOMO").getProvider());
    }

    @Test
    void vnpayAmountIsInHundredths() {
        assertTrue(new VNPayGateway("a").initiatePayment(UUID.randomUUID(), new BigDecimal("360000.00"))
                .paymentUrl().contains("vnp_Amount=36000000&"));
    }

    @Test
    void webhookSignature() {
        PaymentGateway g = new VNPayGateway("a");
        assertTrue(g.verify("{}", g.sign("{}")));
        assertFalse(g.verify("{\"x\":1}", g.sign("{}")));
        assertFalse(g.verify("{}", null));
    }
}
