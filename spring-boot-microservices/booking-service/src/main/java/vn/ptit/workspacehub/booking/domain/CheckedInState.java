package vn.ptit.workspacehub.booking.domain;

public class CheckedInState implements BookingState {
    @Override
    public void complete(Booking booking) {
        booking.transitionTo(BookingStatus.COMPLETED);
    }
}
