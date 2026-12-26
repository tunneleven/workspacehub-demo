package vn.ptit.workspacehub.user.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "users")
public class AppUser {
    public enum Role { MEMBER, SPACE_MANAGER, ADMIN }

    public enum Tier { STANDARD, GOLD }

    @Id
    private UUID id;
    private String email;
    private String passwordHash;
    private String fullName;
    @Enumerated(EnumType.STRING)
    private Role role;
    @Enumerated(EnumType.STRING)
    private Tier membershipTier;
    private Instant createdAt;

    protected AppUser() {}

    public AppUser(UUID id, String email, String passwordHash, String fullName, Role role, Tier tier) {
        this.id = id;
        this.email = email;
        this.passwordHash = passwordHash;
        this.fullName = fullName;
        this.role = role;
        this.membershipTier = tier;
        this.createdAt = Instant.now();
    }

    public void changeAccess(Role newRole, Tier newTier) {
        if (newRole != null) {
            role = newRole;
        }
        if (newTier != null) {
            membershipTier = newTier;
        }
    }

    public UUID getId() { return id; }
    public String getEmail() { return email; }
    public String getPasswordHash() { return passwordHash; }
    public String getFullName() { return fullName; }
    public Role getRole() { return role; }
    public Tier getMembershipTier() { return membershipTier; }
}
