package vn.ptit.workspacehub.payment.gateway;

import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.springframework.stereotype.Component;

/** FACTORY METHOD PATTERN: chon cong thanh toan theo PaymentProvider. */
@Component
public class PaymentGatewayFactory {
    private final Map<PaymentProvider, PaymentGateway> gatewayMap;

    public PaymentGatewayFactory(List<PaymentGateway> gateways) {
        this.gatewayMap = gateways.stream()
                .collect(Collectors.toMap(PaymentGateway::getProvider, Function.identity()));
    }

    public PaymentGateway getGateway(PaymentProvider provider) {
        PaymentGateway gateway = gatewayMap.get(provider);
        if (gateway == null) {
            throw new UnsupportedOperationException("Chưa hỗ trợ cổng: " + provider);
        }
        return gateway;
    }

    public PaymentGateway getGateway(String provider) {
        try {
            return getGateway(PaymentProvider.valueOf(provider.toUpperCase(Locale.ROOT)));
        } catch (IllegalArgumentException e) {
            throw new UnsupportedOperationException("Chưa hỗ trợ cổng: " + provider);
        }
    }
}
