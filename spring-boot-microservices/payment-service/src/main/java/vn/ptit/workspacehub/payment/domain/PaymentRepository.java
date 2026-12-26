package vn.ptit.workspacehub.payment.domain;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface PaymentRepository extends JpaRepository<PaymentTransaction, UUID> {
    Optional<PaymentTransaction> findByBookingId(UUID bookingId);

    List<PaymentTransaction> findTop200ByOrderByPaidAtDesc();
}
