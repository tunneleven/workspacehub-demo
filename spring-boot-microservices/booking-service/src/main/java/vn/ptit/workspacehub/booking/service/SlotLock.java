package vn.ptit.workspacehub.booking.service;

import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

/** Lop 1 chong dat trung: moi slot 30 phut la mot khoa Redis (SETNX, TTL 10 giay). */
@Component
public class SlotLock {
    private static final Logger log = LoggerFactory.getLogger(SlotLock.class);
    private static final Duration TTL = Duration.ofSeconds(10);
    private static final DateTimeFormatter BUCKET =
            DateTimeFormatter.ofPattern("yyyyMMdd:HHmm").withZone(ZoneId.of("Asia/Ho_Chi_Minh"));
    /** Chi xoa khoa khi dung token cua minh, tranh xoa nham khoa cua luong khac. */
    private static final DefaultRedisScript<Long> RELEASE = new DefaultRedisScript<>(
            "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
            Long.class);
    private final StringRedisTemplate redis;

    public SlotLock(StringRedisTemplate redis) {
        this.redis = redis;
    }

    public record Handle(boolean acquired, String token, List<String> keys) {}

    public Handle tryLock(UUID spaceId, Instant start, Instant end) {
        String token = UUID.randomUUID().toString();
        List<String> held = new ArrayList<>();
        try {
            for (Instant t = start; t.isBefore(end); t = t.plus(Duration.ofMinutes(30))) {
                String key = "lock:space:" + spaceId + ":" + BUCKET.format(t);
                if (!Boolean.TRUE.equals(redis.opsForValue().setIfAbsent(key, token, TTL))) {
                    unlock(new Handle(true, token, held));
                    return new Handle(false, token, List.of());
                }
                held.add(key);
            }
        } catch (DataAccessException e) {
            // Redis chet: di tiep, lop 2 (Exclusion Constraint) van dam bao khong dat trung
            log.warn("Redis không phản hồi, chỉ còn ràng buộc PostgreSQL bảo vệ: {}", e.toString());
        }
        return new Handle(true, token, held);
    }

    public void unlock(Handle handle) {
        for (String key : handle.keys()) {
            try {
                redis.execute(RELEASE, List.of(key), handle.token());
            } catch (DataAccessException e) {
                log.warn("Không nhả được khóa {}, khóa tự hết hạn sau 10 giây", key);
            }
        }
    }
}
