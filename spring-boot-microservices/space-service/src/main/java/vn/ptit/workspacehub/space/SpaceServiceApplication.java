package vn.ptit.workspacehub.space;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.cloud.openfeign.EnableFeignClients;

@EnableFeignClients
@SpringBootApplication(scanBasePackages = {"vn.ptit.workspacehub.space", "vn.ptit.workspacehub.common.web",
        "vn.ptit.workspacehub.common.security"})
public class SpaceServiceApplication {
    public static void main(String[] args) {
        SpringApplication.run(SpaceServiceApplication.class, args);
    }
}
