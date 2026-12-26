package vn.ptit.workspacehub.booking.domain;

public class CancelledState implements BookingState {
    @Override
    public void refund(Booking booking) {
        booking.transitionTo(BookingStatus.REFUNDED);
    }
}
