package vn.ptit.workspacehub.space;

import java.math.BigDecimal;
import java.util.List;
import java.util.UUID;
import vn.ptit.workspacehub.space.domain.Space;
import vn.ptit.workspacehub.space.domain.SpaceStatus;
import vn.ptit.workspacehub.space.domain.SpaceType;

/** available = null nghia la chua biet (Booking Service khong phan hoi hoac khong truyen khung gio). */
public record SpaceView(UUID id, UUID branchId, String branchName, String city, String code, String name,
                        SpaceType spaceType, int capacity, BigDecimal hourlyRate, SpaceStatus status,
                        List<String> amenities, Boolean available) {
    public static SpaceView of(Space s) {
        return new SpaceView(s.getId(), s.getBranch().getId(), s.getBranch().getName(), s.getBranch().getCity(),
                s.getCode(), s.getName(), s.getSpaceType(), s.getCapacity(), s.getHourlyRate(), s.getStatus(),
                s.getAmenities().stream().sorted().toList(), null);
    }

    public SpaceView withAvailable(Boolean value) {
        return new SpaceView(id, branchId, branchName, city, code, name, spaceType, capacity, hourlyRate, status,
                amenities, value);
    }
}
