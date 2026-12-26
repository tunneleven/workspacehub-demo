package vn.ptit.workspacehub.space;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import vn.ptit.workspacehub.common.web.ApiException;
import vn.ptit.workspacehub.space.client.AvailabilityClient;
import vn.ptit.workspacehub.space.domain.Branch;
import vn.ptit.workspacehub.space.domain.BranchRepository;
import vn.ptit.workspacehub.space.domain.Space;
import vn.ptit.workspacehub.space.domain.SpaceRepository;
import vn.ptit.workspacehub.space.domain.SpaceStatus;
import vn.ptit.workspacehub.space.domain.SpaceType;
import vn.ptit.workspacehub.space.search.SpaceSearchCriteria;

@Service
public class SpaceCatalogService {
    private static final Logger log = LoggerFactory.getLogger(SpaceCatalogService.class);
    private static final String CACHE_KEY = "cache:spaces:all";
    private static final Duration CACHE_TTL = Duration.ofSeconds(60);
    private final SpaceRepository spaces;
    private final BranchRepository branches;
    private final AvailabilityClient availability;
    private final StringRedisTemplate redis;
    private final ObjectMapper mapper;

    public SpaceCatalogService(SpaceRepository spaces, BranchRepository branches, AvailabilityClient availability,
                               StringRedisTemplate redis, ObjectMapper mapper) {
        this.spaces = spaces;
        this.branches = branches;
        this.availability = availability;
        this.redis = redis;
        this.mapper = mapper;
    }

    public record SpaceRequest(UUID branchId, String code, String name, SpaceType spaceType, Integer capacity,
                               BigDecimal hourlyRate, SpaceStatus status, Set<String> amenities) {}

    public List<SpaceView> search(SpaceSearchCriteria criteria) {
        List<SpaceView> found = all().stream().filter(criteria::matches).toList();
        if (!criteria.hasTimeRange()) {
            return found;
        }
        Optional<Set<UUID>> busy = availability.busySpaceIds(criteria.startTime(), criteria.endTime());
        return busy.map(ids -> found.stream().filter(s -> !ids.contains(s.id()))
                .map(s -> s.withAvailable(true)).toList()).orElse(found);
    }

    /** Cache-aside: doc Redis truoc, truot hoac Redis loi thi doc PostgreSQL. */
    public List<SpaceView> all() {
        try {
            String json = redis.opsForValue().get(CACHE_KEY);
            if (json != null) {
                return mapper.readValue(json, new TypeReference<List<SpaceView>>() {});
            }
        } catch (DataAccessException | JsonProcessingException e) {
            log.warn("Không đọc được cache: {}", e.toString());
        }
        List<SpaceView> data = spaces.findAllByOrderByCode().stream().map(SpaceView::of).toList();
        try {
            redis.opsForValue().set(CACHE_KEY, mapper.writeValueAsString(data), CACHE_TTL);
        } catch (DataAccessException | JsonProcessingException e) {
            log.warn("Không ghi được cache: {}", e.toString());
        }
        return data;
    }

    public SpaceView get(UUID id) {
        return all().stream().filter(s -> s.id().equals(id)).findFirst()
                .orElseThrow(() -> ApiException.notFound("Không tìm thấy không gian."));
    }

    public SpaceView create(SpaceRequest r) {
        return save(new Space(UUID.randomUUID()), r);
    }

    public SpaceView update(UUID id, SpaceRequest r) {
        return save(find(id), r);
    }

    public SpaceView deactivate(UUID id) {
        Space space = find(id);
        space.deactivate();
        SpaceView view = SpaceView.of(spaces.save(space));
        evict();
        return view;
    }

    private Space find(UUID id) {
        return spaces.findById(id).orElseThrow(() -> ApiException.notFound("Không tìm thấy không gian."));
    }

    /** Truong nao khong gui len thi giu gia tri cu. */
    private SpaceView save(Space s, SpaceRequest r) {
        Branch branch = r.branchId() == null ? s.getBranch() : branches.findById(r.branchId())
                .orElseThrow(() -> ApiException.badRequest("Chi nhánh không tồn tại."));
        String code = r.code() == null ? s.getCode() : r.code();
        String name = r.name() == null ? s.getName() : r.name();
        SpaceType type = r.spaceType() == null ? s.getSpaceType() : r.spaceType();
        int capacity = r.capacity() == null ? s.getCapacity() : r.capacity();
        BigDecimal rate = r.hourlyRate() == null ? s.getHourlyRate() : r.hourlyRate();
        if (branch == null || code == null || name == null || type == null || capacity < 1
                || rate == null || rate.signum() <= 0) {
            throw ApiException.badRequest("Thiếu hoặc sai branchId, code, name, spaceType, capacity, hourlyRate.");
        }
        if (spaces.existsByCodeAndIdNot(code, s.getId())) {
            throw new ApiException(HttpStatus.CONFLICT, "Mã không gian đã tồn tại.");
        }
        s.update(branch, code, name, type, capacity, rate, r.status() == null ? s.getStatus() : r.status(),
                Set.copyOf(r.amenities() == null ? s.getAmenities() : r.amenities()));
        SpaceView view = SpaceView.of(spaces.save(s));
        evict();
        return view;
    }

    private void evict() {
        try {
            redis.delete(CACHE_KEY);
        } catch (DataAccessException e) {
            log.warn("Không xóa được cache, dữ liệu cũ tồn tại tối đa 60 giây: {}", e.toString());
        }
    }
}
