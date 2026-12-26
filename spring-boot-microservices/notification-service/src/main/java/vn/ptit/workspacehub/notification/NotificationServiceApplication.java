package vn.ptit.workspacehub.notification;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

@EnableScheduling
@SpringBootApplication(scanBasePackages = {"vn.ptit.workspacehub.notification", "vn.ptit.workspacehub.common.web",
        "vn.ptit.workspacehub.common.security", "vn.ptit.workspacehub.common.messaging"})
public class NotificationServiceApplication {
    public static void main(String[] args) {
        SpringApplication.run(NotificationServiceApplication.class, args);
    }
}
