package vn.ptit.workspacehub.payment.gateway;

import java.math.BigDecimal;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class VNPayGateway extends AbstractPaymentGateway {
    public VNPayGateway(@Value("${wsh.payment.vnpay-secret:vnpay-sandbox-secret}") String secret) {
        super(secret);
    }

    @Override
    public PaymentProvider getProvider() { return PaymentProvider.VNPAY; }

    /** VNPay tinh so tien theo don vi 1/100 dong. */
    @Override
    public PaymentInitResult initiatePayment(UUID bookingId, BigDecimal amount) {
        String ref = newRef("VNP-");
        return new PaymentInitResult(ref, "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?vnp_TxnRef=" + ref
                + "&vnp_Amount=" + amount.movePointRight(2).toBigInteger() + "&vnp_OrderInfo=" + bookingId);
    }

    @Override
    public RefundResult refund(String providerRef, BigDecimal refundAmount) {
        return new RefundResult("VNP-RF-" + providerRef);
    }
}
