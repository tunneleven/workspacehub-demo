package vn.ptit.workspacehub.space;

import java.math.BigDecimal;
import java.time.LocalTime;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import vn.ptit.workspacehub.common.web.ApiException;
import vn.ptit.workspacehub.space.SpaceCatalogService.SpaceRequest;
import vn.ptit.workspacehub.space.domain.Branch;
import vn.ptit.workspacehub.space.domain.BranchRepository;
import vn.ptit.workspacehub.space.domain.SpaceType;
import vn.ptit.workspacehub.space.search.SpaceSearchCriteria;

@RestController
@RequestMapping("/api/v1")
public class SpaceController {
    private final SpaceCatalogService catalog;
    private final BranchRepository branches;

    public SpaceController(SpaceCatalogService catalog, BranchRepository branches) {
        this.catalog = catalog;
        this.branches = branches;
    }

    public record BranchRequest(String name, String address, String city, LocalTime openTime, LocalTime closeTime) {}

    @GetMapping("/branches")
    public List<Branch> branches() {
        return branches.findAll();
    }

    @PostMapping("/branches")
    @PreAuthorize("hasRole('ADMIN')")
    @ResponseStatus(HttpStatus.CREATED)
    public Branch createBranch(@RequestBody BranchRequest r) {
        if (r.name() == null || r.city() == null) {
            throw ApiException.badRequest("Thiếu name hoặc city.");
        }
        return branches.save(new Branch(r.name(), r.address(), r.city(), r.openTime(), r.closeTime()));
    }

    @GetMapping("/spaces")
    public List<SpaceView> all() {
        return catalog.all();
    }

    @GetMapping("/spaces/available")
    public List<SpaceView> available(
            @RequestParam(name = "branchId", required = false) UUID branchId,
            @RequestParam(name = "city", required = false) String city,
            @RequestParam(name = "type", required = false) SpaceType type,
            @RequestParam(name = "minCapacity", defaultValue = "1") int minCapacity,
            @RequestParam(name = "maxPrice", required = false) BigDecimal maxPrice,
            @RequestParam(name = "amenities", required = false) Set<String> amenities,
            @RequestParam(name = "startTime", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime startTime,
            @RequestParam(name = "endTime", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime endTime) {
        SpaceSearchCriteria.Builder builder = new SpaceSearchCriteria.Builder()
                .branch(branchId).city(city).type(type).capacity(minCapacity).priceAtMost(maxPrice);
        if (startTime != null && endTime != null) {
            builder.timeRange(startTime.toInstant(), endTime.toInstant());
        }
        if (amenities != null) {
            amenities.forEach(builder::addAmenity);
        }
        try {
            return catalog.search(builder.build());
        } catch (IllegalArgumentException e) {
            throw ApiException.badRequest(e.getMessage());
        }
    }

    @GetMapping("/spaces/{id}")
    public SpaceView get(@PathVariable("id") UUID id) {
        return catalog.get(id);
    }

    @PostMapping("/spaces")
    @PreAuthorize("hasAnyRole('SPACE_MANAGER','ADMIN')")
    @ResponseStatus(HttpStatus.CREATED)
    public SpaceView create(@RequestBody SpaceRequest r) {
        return catalog.create(r);
    }

    @PutMapping("/spaces/{id}")
    @PreAuthorize("hasAnyRole('SPACE_MANAGER','ADMIN')")
    public SpaceView update(@PathVariable("id") UUID id, @RequestBody SpaceRequest r) {
        return catalog.update(id, r);
    }

    @DeleteMapping("/spaces/{id}")
    @PreAuthorize("hasAnyRole('SPACE_MANAGER','ADMIN')")
    public SpaceView deactivate(@PathVariable("id") UUID id) {
        return catalog.deactivate(id);
    }
}
