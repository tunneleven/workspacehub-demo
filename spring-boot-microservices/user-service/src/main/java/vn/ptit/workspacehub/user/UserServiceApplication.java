package vn.ptit.workspacehub.user;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication(scanBasePackages = {"vn.ptit.workspacehub.user", "vn.ptit.workspacehub.common.web",
        "vn.ptit.workspacehub.common.security"})
public class UserServiceApplication {
    public static void main(String[] args) {
        SpringApplication.run(UserServiceApplication.class, args);
    }
}
