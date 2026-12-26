package vn.ptit.workspacehub.space.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.LocalTime;
import java.util.UUID;

@Entity
@Table(name = "branches")
public class Branch {
    @Id
    private UUID id;
    private String name;
    private String address;
    private String city;
    private LocalTime openTime;
    private LocalTime closeTime;
    private String status;

    protected Branch() {}

    public Branch(String name, String address, String city, LocalTime openTime, LocalTime closeTime) {
        this.id = UUID.randomUUID();
        this.name = name;
        this.address = address;
        this.city = city;
        this.openTime = openTime == null ? LocalTime.of(7, 0) : openTime;
        this.closeTime = closeTime == null ? LocalTime.of(22, 0) : closeTime;
        this.status = "ACTIVE";
    }

    public UUID getId() { return id; }
    public String getName() { return name; }
    public String getAddress() { return address; }
    public String getCity() { return city; }
    public LocalTime getOpenTime() { return openTime; }
    public LocalTime getCloseTime() { return closeTime; }
    public String getStatus() { return status; }
}
