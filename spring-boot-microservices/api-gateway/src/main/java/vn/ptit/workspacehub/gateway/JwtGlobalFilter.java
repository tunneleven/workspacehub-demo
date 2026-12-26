package vn.ptit.workspacehub.gateway;

import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import java.nio.charset.StandardCharsets;
import javax.crypto.SecretKey;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

/** Xac thuc JWT tap trung. Request khong co token hop le bi chan ngay tai Gateway. */
@Component
public class JwtGlobalFilter implements GlobalFilter, Ordered {
    static final String USER_ID = "wsh.userId";
    private final SecretKey key;

    public JwtGlobalFilter(@Value("${wsh.jwt.secret}") String secret) {
        this.key = Keys.hmacShaKeyFor(secret.getBytes(StandardCharsets.UTF_8));
    }

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
        String header = exchange.getRequest().getHeaders().getFirst("Authorization");
        if (header != null && header.startsWith("Bearer ")) {
            try {
                String userId = Jwts.parser().verifyWith(key).build()
                        .parseSignedClaims(header.substring(7)).getPayload().getSubject();
                exchange.getAttributes().put(USER_ID, userId);
                return chain.filter(exchange);
            } catch (JwtException | IllegalArgumentException e) {
                return unauthorized(exchange);
            }
        }
        return isPublic(exchange.getRequest()) ? chain.filter(exchange) : unauthorized(exchange);
    }

    private static boolean isPublic(ServerHttpRequest request) {
        String path = request.getPath().value();
        boolean get = HttpMethod.GET.equals(request.getMethod());
        return path.startsWith("/api/v1/auth/")
                || path.startsWith("/api/v1/payments/webhook/")
                || get && (path.startsWith("/api/v1/spaces") || path.startsWith("/api/v1/branches")
                        || path.startsWith("/docs/"));
    }

    private static Mono<Void> unauthorized(ServerWebExchange exchange) {
        exchange.getResponse().setStatusCode(HttpStatus.UNAUTHORIZED);
        return exchange.getResponse().setComplete();
    }

    @Override
    public int getOrder() {
        return -100; // truoc rate limiter
    }
}
