package vn.ptit.workspacehub.notification;

import java.util.List;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.notification.domain.NotificationLog;
import vn.ptit.workspacehub.notification.domain.NotificationLogRepository;

@RestController
@RequestMapping("/api/v1/notifications")
public class NotificationController {
    private final NotificationLogRepository logs;

    public NotificationController(NotificationLogRepository logs) {
        this.logs = logs;
    }

    @GetMapping
    public List<NotificationLog> list(@AuthenticationPrincipal CurrentUser user) {
        return user.isStaff() ? logs.findTop50ByOrderBySentAtDesc()
                : logs.findTop50ByUserIdOrderBySentAtDesc(user.id().toString());
    }
}
