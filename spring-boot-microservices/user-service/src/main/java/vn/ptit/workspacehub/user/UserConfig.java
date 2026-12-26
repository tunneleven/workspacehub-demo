package vn.ptit.workspacehub.user;

import java.util.UUID;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import vn.ptit.workspacehub.user.domain.AppUser;
import vn.ptit.workspacehub.user.domain.AppUser.Role;
import vn.ptit.workspacehub.user.domain.AppUser.Tier;
import vn.ptit.workspacehub.user.domain.UserRepository;

@Configuration
public class UserConfig {
    @Bean
    PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }

    /** 4 tai khoan demo, mat khau chung Demo@123. */
    @Bean
    ApplicationRunner seedUsers(UserRepository users, PasswordEncoder encoder) {
        return args -> {
            seed(users, encoder, 1, "member@wsh.vn", "Thành viên thường", Role.MEMBER, Tier.STANDARD);
            seed(users, encoder, 2, "gold@wsh.vn", "Thành viên Gold", Role.MEMBER, Tier.GOLD);
            seed(users, encoder, 3, "manager@wsh.vn", "Quản lý chi nhánh", Role.SPACE_MANAGER, Tier.STANDARD);
            seed(users, encoder, 4, "admin@wsh.vn", "Quản trị hệ thống", Role.ADMIN, Tier.STANDARD);
        };
    }

    private static void seed(UserRepository users, PasswordEncoder encoder, int n, String email, String name,
                             Role role, Tier tier) {
        if (!users.existsByEmail(email)) {
            users.save(new AppUser(new UUID(0, n), email, encoder.encode("Demo@123"), name, role, tier));
        }
    }
}
