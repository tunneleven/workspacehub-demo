package vn.ptit.workspacehub.common.web;

import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.dao.OptimisticLockingFailureException;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

@RestControllerAdvice
public class GlobalExceptionHandler {

    @ExceptionHandler(ApiException.class)
    public ResponseEntity<Map<String, Object>> api(ApiException e) {
        return body(e.getStatus().value(), e.getMessage(), e.getBlockedBy());
    }

    /** Lop 3: hai luong cung cap nhat mot don, @Version phat hien va chan luong den sau. */
    @ExceptionHandler(OptimisticLockingFailureException.class)
    public ResponseEntity<Map<String, Object>> optimisticLock(OptimisticLockingFailureException e) {
        return body(409, "Dữ liệu vừa bị luồng khác cập nhật (Optimistic Lock).", "OPTIMISTIC_LOCK");
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    public ResponseEntity<Map<String, Object>> invalid(MethodArgumentNotValidException e) {
        return body(400, "Dữ liệu gửi lên không hợp lệ.", null);
    }

    private static ResponseEntity<Map<String, Object>> body(int status, String message, String blockedBy) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("error", message);
        if (blockedBy != null) {
            body.put("blockedBy", blockedBy);
        }
        return ResponseEntity.status(status).body(body);
    }
}
