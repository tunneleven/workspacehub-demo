package vn.ptit.workspacehub.booking.pricing;

import java.time.Duration;
import java.util.List;

/** STRATEGY PATTERN cho BR-04: ty le hoan tien theo thoi gian con lai truoc gio bat dau. */
public interface RefundPolicy {
    boolean supports(Duration beforeStart);

    int percent();

    List<RefundPolicy> ALL = List.of(new FullRefundPolicy(), new HalfRefundPolicy(), new NoRefundPolicy());

    static int percentFor(Duration beforeStart) {
        return ALL.stream().filter(p -> p.supports(beforeStart)).findFirst().orElseThrow().percent();
    }

    class FullRefundPolicy implements RefundPolicy {
        @Override
        public boolean supports(Duration d) { return d.compareTo(Duration.ofHours(24)) >= 0; }

        @Override
        public int percent() { return 100; }
    }

    class HalfRefundPolicy implements RefundPolicy {
        @Override
        public boolean supports(Duration d) {
            return d.compareTo(Duration.ofHours(2)) >= 0 && d.compareTo(Duration.ofHours(24)) < 0;
        }

        @Override
        public int percent() { return 50; }
    }

    class NoRefundPolicy implements RefundPolicy {
        @Override
        public boolean supports(Duration d) { return d.compareTo(Duration.ofHours(2)) < 0; }

        @Override
        public int percent() { return 0; }
    }
}
