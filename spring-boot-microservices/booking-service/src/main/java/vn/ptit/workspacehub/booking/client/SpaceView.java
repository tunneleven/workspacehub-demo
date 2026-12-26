package vn.ptit.workspacehub.booking.client;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import java.math.BigDecimal;
import java.util.UUID;

@JsonIgnoreProperties(ignoreUnknown = true)
public record SpaceView(UUID id, String branchName, String code, String spaceType, BigDecimal hourlyRate,
                        String status) {}
