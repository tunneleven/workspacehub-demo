-- WorkSpaceHub: PostgreSQL 16, moi service mot database rieng (Database-per-Service).
-- File nay chay tu dong khi container postgres khoi tao lan dau (dung lenh \connect cua psql).
CREATE DATABASE user_db;
CREATE DATABASE space_db;
CREATE DATABASE booking_db;
CREATE DATABASE payment_db;

-- ============================================================ user_db
\connect user_db
CREATE TABLE users (
    id UUID PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(100) NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('MEMBER', 'SPACE_MANAGER', 'ADMIN')),
    membership_tier VARCHAR(20) NOT NULL CHECK (membership_tier IN ('STANDARD', 'GOLD')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE refresh_tokens (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id),
    token_hash VARCHAR(64) UNIQUE NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);

-- =========================================================== space_db
\connect space_db
CREATE TABLE branches (
    id UUID PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    address VARCHAR(255),
    city VARCHAR(100) NOT NULL,
    open_time TIME NOT NULL DEFAULT '07:00',
    close_time TIME NOT NULL DEFAULT '22:00',
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
);
CREATE TABLE spaces (
    id UUID PRIMARY KEY,
    branch_id UUID NOT NULL REFERENCES branches(id),
    code VARCHAR(40) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    space_type VARCHAR(20) NOT NULL CHECK (space_type IN ('HOT_DESK', 'MEETING_ROOM', 'PRIVATE_OFFICE')),
    capacity INT NOT NULL CHECK (capacity > 0),
    hourly_rate NUMERIC(12, 2) NOT NULL CHECK (hourly_rate > 0),
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'MAINTENANCE', 'INACTIVE'))
);
CREATE TABLE space_amenities (
    space_id UUID NOT NULL REFERENCES spaces(id),
    amenity_name VARCHAR(60) NOT NULL,
    PRIMARY KEY (space_id, amenity_name)
);

INSERT INTO branches (id, name, address, city) VALUES
    ('10000000-0000-0000-0000-000000000001', 'WorkSpaceHub Hà Nội', 'Quận Cầu Giấy', 'Hà Nội'),
    ('10000000-0000-0000-0000-000000000002', 'WorkSpaceHub Hải Phòng', 'Quận Lê Chân', 'Hải Phòng'),
    ('10000000-0000-0000-0000-000000000003', 'WorkSpaceHub TP. Hồ Chí Minh', 'Quận 1', 'TP. Hồ Chí Minh');
INSERT INTO spaces (id, branch_id, code, name, space_type, capacity, hourly_rate) VALUES
    ('20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', 'SP-A1', 'Meeting Room A1 (Boardroom)', 'MEETING_ROOM', 10, 150000),
    ('20000000-0000-0000-0000-000000000002', '10000000-0000-0000-0000-000000000001', 'SP-A2', 'Hot Desk Zone B, ghế 12', 'HOT_DESK', 1, 45000),
    ('20000000-0000-0000-0000-000000000003', '10000000-0000-0000-0000-000000000001', 'SP-A3', 'Meeting Room A3', 'MEETING_ROOM', 6, 110000),
    ('20000000-0000-0000-0000-000000000004', '10000000-0000-0000-0000-000000000002', 'SP-HP1', 'Meeting Room C1 (Lê Chân)', 'MEETING_ROOM', 6, 120000),
    ('20000000-0000-0000-0000-000000000005', '10000000-0000-0000-0000-000000000003', 'SP-HCM1', 'Private Office Suite 402', 'PRIVATE_OFFICE', 8, 220000);
INSERT INTO space_amenities (space_id, amenity_name) VALUES
    ('20000000-0000-0000-0000-000000000001', 'Projector'), ('20000000-0000-0000-0000-000000000001', 'Whiteboard'),
    ('20000000-0000-0000-0000-000000000001', 'VideoConf'),
    ('20000000-0000-0000-0000-000000000002', 'Wifi6'), ('20000000-0000-0000-0000-000000000002', 'Monitor27'),
    ('20000000-0000-0000-0000-000000000003', 'Projector'), ('20000000-0000-0000-0000-000000000003', 'Whiteboard'),
    ('20000000-0000-0000-0000-000000000004', 'Projector'), ('20000000-0000-0000-0000-000000000004', 'Whiteboard'),
    ('20000000-0000-0000-0000-000000000005', 'Wifi6'), ('20000000-0000-0000-0000-000000000005', 'Whiteboard'),
    ('20000000-0000-0000-0000-000000000005', 'CoffeeBar');

-- ========================================================= booking_db
\connect booking_db
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE bookings (
    id UUID PRIMARY KEY,
    booking_code VARCHAR(40) UNIQUE NOT NULL,
    user_id UUID NOT NULL,
    user_email VARCHAR(255),
    space_id UUID NOT NULL,
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL,
    status VARCHAR(20) NOT NULL,
    qr_token VARCHAR(128),
    pricing_strategy VARCHAR(60),
    payment_provider VARCHAR(20) NOT NULL,
    refund_pct INT NOT NULL DEFAULT 0,
    refund_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    cancel_reason VARCHAR(500),
    version BIGINT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_valid_range CHECK (end_time > start_time),
    -- Lop 2 chong dat trung: cam tuyet doi 2 khoang thoi gian giao nhau tren cung mot phong
    CONSTRAINT no_double_booking EXCLUDE USING gist (
        space_id WITH =,
        tstzrange(start_time, end_time) WITH &&
    ) WHERE (status IN ('PENDING_HOLD', 'CONFIRMED', 'CHECKED_IN'))
);
CREATE INDEX idx_booking_slot ON bookings (space_id, start_time, end_time);
CREATE INDEX idx_booking_user ON bookings (user_id, created_at DESC);
CREATE TABLE outbox_events (
    id UUID PRIMARY KEY,
    aggregate_id UUID NOT NULL,
    event_type VARCHAR(60) NOT NULL,
    payload JSONB NOT NULL,
    published BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_outbox_pending ON outbox_events (created_at) WHERE published = FALSE;
CREATE TABLE processed_events (event_id UUID PRIMARY KEY);

-- ========================================================= payment_db
\connect payment_db
CREATE TABLE payment_transactions (
    id UUID PRIMARY KEY,
    booking_id UUID UNIQUE NOT NULL,
    user_id UUID NOT NULL,
    user_email VARCHAR(255),
    provider VARCHAR(20) NOT NULL,
    amount NUMERIC(12, 2) NOT NULL,
    status VARCHAR(20) NOT NULL,
    provider_ref VARCHAR(80) NOT NULL,
    payment_url VARCHAR(500),
    refund_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    paid_at TIMESTAMPTZ,
    version BIGINT NOT NULL DEFAULT 0
);
CREATE TABLE outbox_events (
    id UUID PRIMARY KEY,
    aggregate_id UUID NOT NULL,
    event_type VARCHAR(60) NOT NULL,
    payload JSONB NOT NULL,
    published BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_outbox_pending ON outbox_events (created_at) WHERE published = FALSE;
CREATE TABLE processed_events (event_id UUID PRIMARY KEY);
