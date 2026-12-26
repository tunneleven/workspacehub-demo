package vn.ptit.workspacehub.common.web;

import org.springframework.http.HttpStatus;

/** Loi nghiep vu co ma HTTP. blockedBy cho biet lop nao da chan (REDIS_LOCK, DB_EXCLUSION...). */
public class ApiException extends RuntimeException {
    private final HttpStatus status;
    private final String blockedBy;

    public ApiException(HttpStatus status, String message) {
        this(status, message, null);
    }

    public ApiException(HttpStatus status, String message, String blockedBy) {
        super(message);
        this.status = status;
        this.blockedBy = blockedBy;
    }

    public HttpStatus getStatus() { return status; }

    public String getBlockedBy() { return blockedBy; }

    public static ApiException badRequest(String message) { return new ApiException(HttpStatus.BAD_REQUEST, message); }

    public static ApiException notFound(String message) { return new ApiException(HttpStatus.NOT_FOUND, message); }

    public static ApiException forbidden(String message) { return new ApiException(HttpStatus.FORBIDDEN, message); }
}
