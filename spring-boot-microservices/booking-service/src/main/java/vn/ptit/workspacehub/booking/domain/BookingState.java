package vn.ptit.workspacehub.booking.domain;

import java.time.Instant;

/** STATE PATTERN. Mac dinh moi thao tac deu bi chan, tung trang thai chi mo dung thao tac hop le. */
public interface BookingState {
    default void confirm(Booking booking) { deny(booking, "xác nhận"); }

    default void checkIn(Booking booking, String qrToken, Instant now) { deny(booking, "check-in"); }

    default void cancel(Booking booking, String reason, int refundPercent) { deny(booking, "hủy"); }

    default void expire(Booking booking, String reason) { deny(booking, "cho hết hạn"); }

    default void complete(Booking booking) { deny(booking, "hoàn tất"); }

    default void refund(Booking booking) { deny(booking, "hoàn tiền"); }

    private static void deny(Booking booking, String action) {
        throw new IllegalStateException(
                "Không thể " + action + " khi đơn đang ở trạng thái " + booking.getStatus() + ".");
    }
}
