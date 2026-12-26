package vn.ptit.workspacehub.user;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.common.security.JwtService;
import vn.ptit.workspacehub.common.web.ApiException;
import vn.ptit.workspacehub.user.domain.AppUser;
import vn.ptit.workspacehub.user.domain.RefreshToken;
import vn.ptit.workspacehub.user.domain.RefreshTokenRepository;
import vn.ptit.workspacehub.user.domain.UserRepository;

@Service
public class AuthService {
    private static final Duration REFRESH_TTL = Duration.ofDays(7);
    private final UserRepository users;
    private final RefreshTokenRepository refreshTokens;
    private final PasswordEncoder encoder;
    private final JwtService jwt;
    private final SecureRandom random = new SecureRandom();

    public AuthService(UserRepository users, RefreshTokenRepository refreshTokens, PasswordEncoder encoder,
                       JwtService jwt) {
        this.users = users;
        this.refreshTokens = refreshTokens;
        this.encoder = encoder;
        this.jwt = jwt;
    }

    public record UserView(UUID id, String email, String fullName, String role, String membershipTier) {
        public static UserView of(AppUser u) {
            return new UserView(u.getId(), u.getEmail(), u.getFullName(), u.getRole().name(),
                    u.getMembershipTier().name());
        }
    }

    public record Tokens(String accessToken, String refreshToken, String tokenType, UserView user) {}

    @Transactional
    public Tokens register(String email, String password, String fullName) {
        String normalized = email.trim().toLowerCase(Locale.ROOT);
        if (users.existsByEmail(normalized)) {
            throw new ApiException(HttpStatus.CONFLICT, "Email đã được đăng ký.");
        }
        // Nguoi tu dang ky luon la MEMBER hang STANDARD
        return issue(users.save(new AppUser(UUID.randomUUID(), normalized, encoder.encode(password), fullName,
                AppUser.Role.MEMBER, AppUser.Tier.STANDARD)));
    }

    @Transactional
    public Tokens login(String email, String password) {
        AppUser user = users.findByEmail(email.trim().toLowerCase(Locale.ROOT))
                .filter(u -> encoder.matches(password, u.getPasswordHash()))
                .orElseThrow(() -> new ApiException(HttpStatus.UNAUTHORIZED, "Sai email hoặc mật khẩu."));
        return issue(user);
    }

    /** Moi refresh token chi dung mot lan. */
    @Transactional
    public Tokens refresh(String token) {
        RefreshToken stored = refreshTokens.findByTokenHash(sha256(token))
                .filter(t -> !t.isExpired())
                .orElseThrow(() -> new ApiException(HttpStatus.UNAUTHORIZED,
                        "Refresh token không hợp lệ hoặc đã hết hạn."));
        refreshTokens.delete(stored);
        return issue(users.findById(stored.getUserId())
                .orElseThrow(() -> ApiException.notFound("Không tìm thấy người dùng.")));
    }

    private Tokens issue(AppUser user) {
        byte[] raw = new byte[32];
        random.nextBytes(raw);
        String refresh = Base64.getUrlEncoder().withoutPadding().encodeToString(raw);
        refreshTokens.save(new RefreshToken(user.getId(), sha256(refresh), Instant.now().plus(REFRESH_TTL)));
        String access = jwt.issue(new CurrentUser(user.getId(), user.getEmail(), user.getRole().name(),
                user.getMembershipTier().name()));
        return new Tokens(access, refresh, "Bearer", UserView.of(user));
    }

    private static String sha256(String text) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(text.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
