package vn.ptit.workspacehub.notification.channel;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** Mo phong Firebase FCM: chi ghi log, chua gui toi thiet bi that. */
@Component
public class PushChannel implements NotificationChannel {
    private static final Logger log = LoggerFactory.getLogger(PushChannel.class);

    @Override
    public String name() { return "PUSH"; }

    @Override
    public void send(String userId, String email, String subject, String message, byte[] qrPng) {
        log.info("[PUSH] user={} {}: {}", userId, subject, message);
    }
}
