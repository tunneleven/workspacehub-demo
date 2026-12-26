package vn.ptit.workspacehub.booking.client;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import feign.FeignException;
import io.github.resilience4j.circuitbreaker.annotation.CircuitBreaker;
import io.github.resilience4j.retry.annotation.Retry;
import java.time.Duration;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import vn.ptit.workspacehub.common.web.ApiException;

/** Timeout 2 giay (cau hinh Feign) + Retry 2 lan + Circuit Breaker + fallback Redis cache. */
@Component
public class SpaceCatalog {
    private static final Logger log = LoggerFactory.getLogger(SpaceCatalog.class);
    private final SpaceClient client;
    private final StringRedisTemplate redis;
    private final ObjectMapper mapper;

    public SpaceCatalog(SpaceClient client, StringRedisTemplate redis, ObjectMapper mapper) {
        this.client = client;
        this.redis = redis;
        this.mapper = mapper;
    }

    @Retry(name = "space", fallbackMethod = "fromCache")
    @CircuitBreaker(name = "space")
    public SpaceView get(UUID id) {
        SpaceView space = client.get(id);
        try {
            redis.opsForValue().set(key(id), mapper.writeValueAsString(space), Duration.ofHours(1));
        } catch (DataAccessException | JsonProcessingException e) {
            log.warn("Không ghi được cache không gian: {}", e.toString());
        }
        return space;
    }

    /** 404 la cau tra loi hop le cua Space Service, khong phai su co. */
    SpaceView fromCache(UUID id, FeignException.NotFound e) {
        throw ApiException.notFound("Không tìm thấy không gian.");
    }

    SpaceView fromCache(UUID id, Throwable cause) {
        log.warn("Space Service lỗi, đọc cache: {}", cause.toString());
        try {
            String json = redis.opsForValue().get(key(id));
            if (json != null) {
                return mapper.readValue(json, SpaceView.class);
            }
        } catch (DataAccessException | JsonProcessingException e) {
            log.warn("Không đọc được cache không gian: {}", e.toString());
        }
        throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "Space Service tạm thời không phản hồi.");
    }

    private static String key(UUID id) {
        return "cache:space:" + id;
    }
}
