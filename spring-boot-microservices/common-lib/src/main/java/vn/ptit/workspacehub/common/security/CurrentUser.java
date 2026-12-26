package vn.ptit.workspacehub.common.security;

import java.util.UUID;

/** Nguoi dung lay tu JWT, dung voi @AuthenticationPrincipal. */
public record CurrentUser(UUID id, String email, String role, String tier) {
    public boolean isStaff() {
        return "SPACE_MANAGER".equals(role) || "ADMIN".equals(role);
    }

    public boolean isGold() {
        return "GOLD".equals(tier);
    }
}
