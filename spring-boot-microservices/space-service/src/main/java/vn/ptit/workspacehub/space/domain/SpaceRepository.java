package vn.ptit.workspacehub.space.domain;

import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface SpaceRepository extends JpaRepository<Space, UUID> {
    List<Space> findAllByOrderByCode();

    boolean existsByCodeAndIdNot(String code, UUID id);
}
