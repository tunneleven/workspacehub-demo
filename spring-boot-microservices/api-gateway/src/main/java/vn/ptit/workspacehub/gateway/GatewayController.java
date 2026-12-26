package vn.ptit.workspacehub.gateway;

import java.util.List;
import java.util.Map;
import org.springframework.cloud.client.discovery.ReactiveDiscoveryClient;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

@RestController
public class GatewayController {
    private static final List<String> SERVICES = List.of(
            "user-service", "space-service", "booking-service", "payment-service", "notification-service");
    private final ReactiveDiscoveryClient discovery;

    public GatewayController(ReactiveDiscoveryClient discovery) {
        this.discovery = discovery;
    }

    /** Dau ra cua Circuit Breaker khi service phia sau loi hoac qua cham. */
    @RequestMapping("/fallback/{service}")
    public ResponseEntity<Map<String, Object>> fallback(@PathVariable("service") String service) {
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                .body(Map.of("error", service + " không phản hồi.", "circuit", "FALLBACK"));
    }

    /** Trang thai 5 service lay tu Eureka, phuc vu Buoc 1 cua kich ban demo. */
    @GetMapping("/api/v1/system/services")
    public Mono<List<ServiceStatus>> services() {
        return Flux.fromIterable(SERVICES)
                .concatMap(name -> discovery.getInstances(name)
                        .map(i -> new Instance(i.getHost(), i.getPort()))
                        .collectList()
                        .map(list -> new ServiceStatus(name, list.isEmpty() ? "DOWN" : "UP", list)))
                .collectList();
    }

    public record Instance(String host, int port) {}

    public record ServiceStatus(String name, String status, List<Instance> instances) {}
}
