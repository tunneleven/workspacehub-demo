package vn.ptit.workspacehub.notification.domain;

import java.util.List;
import org.springframework.data.mongodb.repository.MongoRepository;

public interface NotificationLogRepository extends MongoRepository<NotificationLog, String> {
    List<NotificationLog> findTop50ByOrderBySentAtDesc();

    List<NotificationLog> findTop50ByUserIdOrderBySentAtDesc(String userId);
}
