package vn.ptit.workspacehub.space.search;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import vn.ptit.workspacehub.space.SpaceView;
import vn.ptit.workspacehub.space.domain.SpaceStatus;
import vn.ptit.workspacehub.space.domain.SpaceType;

class SpaceSearchCriteriaTest {
    private static final SpaceView ROOM = new SpaceView(UUID.randomUUID(), UUID.randomUUID(), "CN", "Hà Nội", "SP-A1",
            "A1", SpaceType.MEETING_ROOM, 10, new BigDecimal("150000"), SpaceStatus.ACTIVE,
            List.of("Projector", "Whiteboard"), null);

    @Test
    void matchesAllCriteria() {
        assertTrue(new SpaceSearchCriteria.Builder().city("hà nội").type(SpaceType.MEETING_ROOM).capacity(6)
                .priceAtMost(new BigDecimal("150000")).addAmenity("Projector").build().matches(ROOM));
    }

    @Test
    void rejectsWhenOneCriterionFails() {
        assertFalse(new SpaceSearchCriteria.Builder().capacity(11).build().matches(ROOM));
        assertFalse(new SpaceSearchCriteria.Builder().addAmenity("CoffeeBar").build().matches(ROOM));
        assertFalse(new SpaceSearchCriteria.Builder().priceAtMost(new BigDecimal("149999")).build().matches(ROOM));
    }

    @Test
    void buildValidatesTimeRange() {
        Instant now = Instant.now();
        assertThrows(IllegalArgumentException.class,
                () -> new SpaceSearchCriteria.Builder().timeRange(now, now).build());
    }
}
