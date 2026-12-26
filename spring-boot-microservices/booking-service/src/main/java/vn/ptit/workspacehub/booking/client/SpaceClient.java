package vn.ptit.workspacehub.booking.client;

import java.util.List;
import java.util.UUID;
import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;

/** OpenFeign goi Space Catalog Service qua Eureka, co can bang tai. */
@FeignClient(name = "space-service")
public interface SpaceClient {
    @GetMapping("/api/v1/spaces/{id}")
    SpaceView get(@PathVariable("id") UUID id);

    @GetMapping("/api/v1/spaces")
    List<SpaceView> all();
}
