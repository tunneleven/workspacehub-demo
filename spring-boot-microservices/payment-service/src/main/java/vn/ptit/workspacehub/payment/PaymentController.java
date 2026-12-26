package vn.ptit.workspacehub.payment;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.payment.domain.PaymentRepository;
import vn.ptit.workspacehub.payment.domain.PaymentTransaction;

@RestController
@RequestMapping("/api/v1/payments")
public class PaymentController {
    private final PaymentService service;
    private final PaymentRepository payments;

    public PaymentController(PaymentService service, PaymentRepository payments) {
        this.service = service;
        this.payments = payments;
    }

    public record SandboxRequest(boolean success) {}

    public record PaymentView(UUID id, UUID bookingId, String provider, BigDecimal amount, String status,
                              String providerRef, String providerUrl, BigDecimal refundAmount, Instant paidAt) {
        static PaymentView of(PaymentTransaction p) {
            return new PaymentView(p.getId(), p.getBookingId(), p.getProvider().name(), p.getAmount(),
                    p.getStatus().name(), p.getProviderRef(), p.getPaymentUrl(), p.getRefundAmount(), p.getPaidAt());
        }
    }

    /** Doc body dang byte de chu ky HMAC duoc tinh tren dung noi dung goc. */
    @PostMapping("/webhook/{provider}")
    public PaymentView webhook(@PathVariable("provider") String provider, @RequestBody byte[] body,
                               @RequestHeader(name = "X-Signature", required = false) String signature) {
        return PaymentView.of(service.handleWebhook(provider, new String(body, StandardCharsets.UTF_8), signature));
    }

    @PostMapping("/sandbox/{bookingId}")
    public PaymentView sandbox(@PathVariable("bookingId") UUID bookingId, @RequestBody SandboxRequest r,
                               @AuthenticationPrincipal CurrentUser user) {
        return PaymentView.of(service.sandbox(bookingId, r.success(), user));
    }

    @GetMapping("/checkout/{bookingId}")
    public PaymentView checkout(@PathVariable("bookingId") UUID bookingId,
                                @AuthenticationPrincipal CurrentUser user) {
        return PaymentView.of(service.get(bookingId, user));
    }

    /** Lich su giao dich phuc vu doi soat (FR-12). */
    @GetMapping
    @PreAuthorize("hasAnyRole('SPACE_MANAGER','ADMIN')")
    public List<PaymentView> transactions() {
        return payments.findTop200ByOrderByPaidAtDesc().stream().map(PaymentView::of).toList();
    }
}
