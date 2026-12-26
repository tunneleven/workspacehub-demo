package vn.ptit.workspacehub.space.domain;

import jakarta.persistence.CollectionTable;
import jakarta.persistence.Column;
import jakarta.persistence.ElementCollection;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.math.BigDecimal;
import java.util.HashSet;
import java.util.Set;
import java.util.UUID;

@Entity
@Table(name = "spaces")
public class Space {
    @Id
    private UUID id;
    @ManyToOne(fetch = FetchType.EAGER, optional = false)
    @JoinColumn(name = "branch_id")
    private Branch branch;
    private String code;
    private String name;
    @Enumerated(EnumType.STRING)
    private SpaceType spaceType;
    private int capacity;
    private BigDecimal hourlyRate;
    @Enumerated(EnumType.STRING)
    private SpaceStatus status = SpaceStatus.ACTIVE;
    @ElementCollection(fetch = FetchType.EAGER)
    @CollectionTable(name = "space_amenities", joinColumns = @JoinColumn(name = "space_id"))
    @Column(name = "amenity_name")
    private Set<String> amenities = new HashSet<>();

    protected Space() {}

    public Space(UUID id) {
        this.id = id;
    }

    public void update(Branch branch, String code, String name, SpaceType type, int capacity, BigDecimal hourlyRate,
                       SpaceStatus status, Set<String> amenities) {
        this.branch = branch;
        this.code = code;
        this.name = name;
        this.spaceType = type;
        this.capacity = capacity;
        this.hourlyRate = hourlyRate;
        this.status = status;
        this.amenities.clear();
        this.amenities.addAll(amenities);
    }

    /** Soft delete: giu lai lich su dat cho. */
    public void deactivate() { status = SpaceStatus.INACTIVE; }

    public UUID getId() { return id; }
    public Branch getBranch() { return branch; }
    public String getCode() { return code; }
    public String getName() { return name; }
    public SpaceType getSpaceType() { return spaceType; }
    public int getCapacity() { return capacity; }
    public BigDecimal getHourlyRate() { return hourlyRate; }
    public SpaceStatus getStatus() { return status; }
    public Set<String> getAmenities() { return amenities; }
}
