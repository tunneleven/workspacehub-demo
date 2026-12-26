package vn.ptit.workspacehub.user;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.common.web.ApiException;
import vn.ptit.workspacehub.user.AuthService.Tokens;
import vn.ptit.workspacehub.user.AuthService.UserView;
import vn.ptit.workspacehub.user.domain.AppUser;
import vn.ptit.workspacehub.user.domain.UserRepository;

@RestController
@RequestMapping("/api/v1")
public class UserController {
    private final AuthService auth;
    private final UserRepository users;

    public UserController(AuthService auth, UserRepository users) {
        this.auth = auth;
        this.users = users;
    }

    public record RegisterRequest(@NotBlank @Email String email, @NotBlank @Size(min = 6) String password,
                                  @NotBlank String fullName) {}

    public record LoginRequest(@NotBlank String email, @NotBlank String password) {}

    public record RefreshRequest(@NotBlank String refreshToken) {}

    public record AccessRequest(AppUser.Role role, AppUser.Tier membershipTier) {}

    @PostMapping("/auth/register")
    @ResponseStatus(HttpStatus.CREATED)
    public Tokens register(@Valid @RequestBody RegisterRequest r) {
        return auth.register(r.email(), r.password(), r.fullName());
    }

    @PostMapping("/auth/login")
    public Tokens login(@Valid @RequestBody LoginRequest r) {
        return auth.login(r.email(), r.password());
    }

    @PostMapping("/auth/refresh")
    public Tokens refresh(@Valid @RequestBody RefreshRequest r) {
        return auth.refresh(r.refreshToken());
    }

    @GetMapping("/users/me")
    public UserView me(@AuthenticationPrincipal CurrentUser user) {
        return UserView.of(find(user.id()));
    }

    @GetMapping("/users")
    @PreAuthorize("hasRole('ADMIN')")
    public List<UserView> list() {
        return users.findAll().stream().map(UserView::of).toList();
    }

    @PatchMapping("/users/{id}")
    @PreAuthorize("hasRole('ADMIN')")
    @Transactional
    public UserView changeAccess(@PathVariable("id") UUID id, @RequestBody AccessRequest r) {
        AppUser user = find(id);
        user.changeAccess(r.role(), r.membershipTier());
        return UserView.of(user);
    }

    private AppUser find(UUID id) {
        return users.findById(id).orElseThrow(() -> ApiException.notFound("Không tìm thấy người dùng."));
    }
}
