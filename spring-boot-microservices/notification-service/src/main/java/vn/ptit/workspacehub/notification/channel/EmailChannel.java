package vn.ptit.workspacehub.notification.channel;

import jakarta.mail.MessagingException;
import jakarta.mail.internet.MimeMessage;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.mail.javamail.MimeMessageHelper;
import org.springframework.stereotype.Component;

/** Gui email qua SMTP. Moi truong demo dung Mailpit de xem thu tai http://localhost:8025. */
@Component
public class EmailChannel implements NotificationChannel {
    private final JavaMailSender mailSender;
    private final String from;

    public EmailChannel(JavaMailSender mailSender, @Value("${wsh.mail.from:no-reply@wsh.vn}") String from) {
        this.mailSender = mailSender;
        this.from = from;
    }

    @Override
    public String name() { return "EMAIL"; }

    @Override
    public void send(String userId, String email, String subject, String message, byte[] qrPng) {
        if (email == null || email.isBlank()) {
            return;
        }
        try {
            MimeMessage mime = mailSender.createMimeMessage();
            MimeMessageHelper helper = new MimeMessageHelper(mime, qrPng != null, "UTF-8");
            helper.setFrom(from);
            helper.setTo(email);
            helper.setSubject(subject);
            helper.setText(message);
            if (qrPng != null) {
                helper.addAttachment("qr-check-in.png", new ByteArrayResource(qrPng));
            }
            mailSender.send(mime);
        } catch (MessagingException e) {
            throw new IllegalStateException("Không tạo được email", e);
        }
    }
}
