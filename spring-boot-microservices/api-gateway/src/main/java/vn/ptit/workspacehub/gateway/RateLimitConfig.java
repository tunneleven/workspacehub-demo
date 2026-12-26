package vn.ptit.workspacehub.gateway;

import org.springframework.cloud.gateway.filter.ratelimit.KeyResolver;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import reactor.core.publisher.Mono;

@Configuration
public class RateLimitConfig {
    /** Gioi han toc do theo tung nguoi dung; khach chua dang nhap tinh theo dia chi IP. */
    @Bean
    KeyResolver userKeyResolver() {
        return exchange -> {
            Object userId = exchange.getAttribute(JwtGlobalFilter.USER_ID);
            if (userId != null) {
                return Mono.just(userId.toString());
            }
            var address = exchange.getRequest().getRemoteAddress();
            return Mono.just(address == null ? "unknown" : address.getAddress().getHostAddress());
        };
    }
}
