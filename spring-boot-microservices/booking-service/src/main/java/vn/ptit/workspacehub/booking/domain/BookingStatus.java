package vn.ptit.workspacehub.booking.domain;

/** 7 trang thai cua don; moi trang thai gan voi mot doi tuong BookingState. */
public enum BookingStatus {
    PENDING_HOLD(new PendingHoldState()),
    CONFIRMED(new ConfirmedState()),
    CHECKED_IN(new CheckedInState()),
    CANCELLED(new CancelledState()),
    // Trang thai ket thuc: khong mo them thao tac nao
    COMPLETED(new BookingState() {}),
    REFUNDED(new BookingState() {}),
    EXPIRED(new BookingState() {});

    private final BookingState state;

    BookingStatus(BookingState state) {
        this.state = state;
    }

    BookingState state() { return state; }
}
