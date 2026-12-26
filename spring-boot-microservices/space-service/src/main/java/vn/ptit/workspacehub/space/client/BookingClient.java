package vn.ptit.workspacehub.space.client;

import java.util.Set;
import java.util.UUID;
import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;

@FeignClient(name = "booking-service")
public interface BookingClient {
    @GetMapping("/internal/bookings/busy")
    Set<UUID> busySpaceIds(@RequestParam("startTime") String startTime, @RequestParam("endTime") String endTime);
}
