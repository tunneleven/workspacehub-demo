package vn.ptit.workspacehub.space.search;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.HashSet;
import java.util.Set;
import java.util.UUID;
import vn.ptit.workspacehub.space.SpaceView;
import vn.ptit.workspacehub.space.domain.SpaceStatus;
import vn.ptit.workspacehub.space.domain.SpaceType;

/** BUILDER PATTERN: tieu chi tim kiem bat bien, chi tao duoc qua Builder.build(). */
public final class SpaceSearchCriteria {
    private final UUID branchId;
    private final String city;
    private final SpaceType spaceType;
    private final int minCapacity;
    private final BigDecimal maxPrice;
    private final Instant startTime;
    private final Instant endTime;
    private final Set<String> amenities;

    private SpaceSearchCriteria(Builder b) {
        this.branchId = b.branchId;
        this.city = b.city;
        this.spaceType = b.spaceType;
        this.minCapacity = b.minCapacity;
        this.maxPrice = b.maxPrice;
        this.startTime = b.startTime;
        this.endTime = b.endTime;
        this.amenities = Set.copyOf(b.amenities);
    }

    public boolean matches(SpaceView s) {
        return s.status() == SpaceStatus.ACTIVE
                && (branchId == null || branchId.equals(s.branchId()))
                && (city == null || city.equalsIgnoreCase(s.city()))
                && (spaceType == null || spaceType == s.spaceType())
                && s.capacity() >= minCapacity
                && (maxPrice == null || s.hourlyRate().compareTo(maxPrice) <= 0)
                && s.amenities().containsAll(amenities);
    }

    public boolean hasTimeRange() { return startTime != null && endTime != null; }
    public Instant startTime() { return startTime; }
    public Instant endTime() { return endTime; }

    public static class Builder {
        private UUID branchId;
        private String city;
        private SpaceType spaceType;
        private int minCapacity = 1;
        private BigDecimal maxPrice;
        private Instant startTime;
        private Instant endTime;
        private final Set<String> amenities = new HashSet<>();

        public Builder branch(UUID id) { this.branchId = id; return this; }
        public Builder city(String c) { this.city = c == null || c.isBlank() ? null : c; return this; }
        public Builder type(SpaceType t) { this.spaceType = t; return this; }
        public Builder capacity(int cap) { this.minCapacity = cap; return this; }
        public Builder priceAtMost(BigDecimal price) { this.maxPrice = price; return this; }
        public Builder timeRange(Instant s, Instant e) { this.startTime = s; this.endTime = e; return this; }
        public Builder addAmenity(String a) { this.amenities.add(a); return this; }

        public SpaceSearchCriteria build() {
            if (startTime != null && endTime != null && !endTime.isAfter(startTime)) {
                throw new IllegalArgumentException("endTime phải sau startTime.");
            }
            return new SpaceSearchCriteria(this);
        }
    }
}
