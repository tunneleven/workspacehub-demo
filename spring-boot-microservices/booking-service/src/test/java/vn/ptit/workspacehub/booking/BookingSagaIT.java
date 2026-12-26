package vn.ptit.workspacehub.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.stream.IntStream;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.containers.RabbitMQContainer;
import org.testcontainers.utility.MountableFile;
import vn.ptit.workspacehub.booking.client.SpaceClient;
import vn.ptit.workspacehub.booking.client.SpaceView;
import vn.ptit.workspacehub.booking.domain.Booking;
import vn.ptit.workspacehub.booking.domain.BookingRepository;
import vn.ptit.workspacehub.booking.domain.BookingStatus;
import vn.ptit.workspacehub.booking.service.BookingService;
import vn.ptit.workspacehub.common.messaging.RabbitConfig;
import vn.ptit.workspacehub.common.security.CurrentUser;
import vn.ptit.workspacehub.common.web.ApiException;

/** Integration Test voi PostgreSQL, Redis, RabbitMQ that (Testcontainers). Chay: mvn verify */
@SpringBootTest(properties = {"spring.cloud.config.enabled=false", "eureka.client.enabled=false",
        "management.tracing.enabled=false"})
class BookingSagaIT {
    private static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:16-alpine")
            .withCopyFileToContainer(MountableFile.forHostPath("../database/schema.sql"),
                    "/docker-entrypoint-initdb.d/schema.sql");
    private static final RabbitMQContainer RABBIT = new RabbitMQContainer("rabbitmq:3.13-management-alpine");
    private static final GenericContainer<?> REDIS = new GenericContainer<>("redis:7-alpine").withExposedPorts(6379);
    private static final CurrentUser USER = new CurrentUser(UUID.randomUUID(), "a@wsh.vn", "MEMBER", "STANDARD");

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry r) {
        POSTGRES.start();
        RABBIT.start();
        REDIS.start();
        r.add("spring.datasource.url", () -> "jdbc:postgresql://" + POSTGRES.getHost() + ":"
                + POSTGRES.getMappedPort(5432) + "/booking_db");
        r.add("spring.datasource.username", POSTGRES::getUsername);
        r.add("spring.datasource.password", POSTGRES::getPassword);
        r.add("spring.rabbitmq.host", RABBIT::getHost);
        r.add("spring.rabbitmq.port", RABBIT::getAmqpPort);
        r.add("spring.rabbitmq.username", RABBIT::getAdminUsername);
        r.add("spring.rabbitmq.password", RABBIT::getAdminPassword);
        r.add("spring.data.redis.host", REDIS::getHost);
        r.add("spring.data.redis.port", () -> REDIS.getMappedPort(6379));
    }

    @MockBean
    private SpaceClient spaceClient;
    @Autowired
    private BookingService service;
    @Autowired
    private BookingRepository bookings;
    @Autowired
    private RabbitTemplate rabbit;
    private UUID space;
    private Instant start;

    @BeforeEach
    void setUp() {
        space = UUID.randomUUID();
        start = Instant.now().plus(Duration.ofDays(3)).truncatedTo(ChronoUnit.DAYS).plus(Duration.ofHours(2));
        when(spaceClient.get(any())).thenReturn(
                new SpaceView(space, "HN", "SP-A1", "MEETING_ROOM", new BigDecimal("150000"), "ACTIVE"));
    }

    private Booking book() {
        return service.create(space, start, start.plus(Duration.ofHours(2)), "VNPAY", null, USER);
    }

    private void publish(String type, UUID bookingId) {
        rabbit.convertAndSend(RabbitConfig.EXCHANGE, type, "{\"eventId\":\"" + UUID.randomUUID() + "\",\"type\":\""
                + type + "\",\"aggregateId\":\"" + bookingId + "\",\"data\":{}}");
    }

    private void waitFor(UUID id, BookingStatus expected) throws InterruptedException {
        for (int i = 0; i < 100 && bookings.findById(id).orElseThrow().getStatus() != expected; i++) {
            Thread.sleep(100);
        }
        assertEquals(expected, bookings.findById(id).orElseThrow().getStatus());
    }

    @Test
    void tc03_only1Of50ConcurrentRequestsWins() throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(50);
        Callable<Integer> attempt = () -> {
            try {
                book();
                return 201;
            } catch (ApiException e) {
                return e.getStatus().value();
            }
        };
        List<Future<Integer>> results = pool.invokeAll(IntStream.range(0, 50).mapToObj(i -> attempt).toList());
        pool.shutdown();
        int created = 0;
        int conflict = 0;
        for (Future<Integer> f : results) {
            created += f.get() == 201 ? 1 : 0;
            conflict += f.get() == 409 ? 1 : 0;
        }
        assertEquals(Map.of("created", 1, "conflict", 49), Map.of("created", created, "conflict", conflict));
    }

    @Test
    void paymentSucceededConfirmsBooking() throws Exception {
        Booking b = book();
        publish("payment.succeeded", b.getId());
        waitFor(b.getId(), BookingStatus.CONFIRMED);
    }

    @Test
    void tc04_paymentFailedReleasesTheSlot() throws Exception {
        Booking b = book();
        publish("payment.failed", b.getId());
        waitFor(b.getId(), BookingStatus.CANCELLED);
        assertEquals(BookingStatus.PENDING_HOLD, book().getStatus());
    }
}
