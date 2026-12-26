package vn.ptit.workspacehub.notification.channel;

/** Kenh gui tin. Them kenh moi (SMS, Zalo...) chi can them mot bean. */
public interface NotificationChannel {
    String name();

    void send(String userId, String email, String subject, String message, byte[] qrPng);
}
