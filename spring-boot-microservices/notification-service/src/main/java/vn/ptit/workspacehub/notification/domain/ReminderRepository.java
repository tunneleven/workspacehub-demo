package vn.ptit.workspacehub.notification.domain;

import java.time.Instant;
import java.util.List;
import org.springframework.data.mongodb.repository.MongoRepository;

public interface ReminderRepository extends MongoRepository<Reminder, String> {
    List<Reminder> findByStartTimeBefore(Instant limit);
}
