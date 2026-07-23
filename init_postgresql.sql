-- 多智能体旅行助手 PostgreSQL 数据库结构
-- 当前版本不包含报价、支付和退款表。

BEGIN;

CREATE SCHEMA IF NOT EXISTS travel;
SET LOCAL search_path TO travel;

-- 用户表
CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    username VARCHAR(100) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    passenger_id VARCHAR(100) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 供应商表
CREATE TABLE IF NOT EXISTS suppliers (
    id BIGSERIAL PRIMARY KEY,
    code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(200) NOT NULL,
    service_type VARCHAR(20) NOT NULL
        CHECK (service_type IN ('flight', 'hotel', 'car', 'trip', 'multiple')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 产品公共表
CREATE TABLE IF NOT EXISTS products (
    id BIGSERIAL PRIMARY KEY,
    supplier_id BIGINT NOT NULL REFERENCES suppliers(id),
    product_type VARCHAR(20) NOT NULL
        CHECK (product_type IN ('flight', 'hotel', 'car', 'trip')),
    external_product_id VARCHAR(100),
    name VARCHAR(200) NOT NULL,
    base_amount_minor BIGINT NOT NULL DEFAULT 0
        CHECK (base_amount_minor >= 0),
    currency CHAR(3) NOT NULL DEFAULT 'CNY'
        CHECK (currency ~ '^[A-Z]{3}$'),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    attributes JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (supplier_id, product_type, external_product_id)
);

-- 航班产品表
CREATE TABLE IF NOT EXISTS flight_products (
    product_id BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    flight_no VARCHAR(20) NOT NULL,
    departure_airport VARCHAR(10) NOT NULL,
    arrival_airport VARCHAR(10) NOT NULL,
    scheduled_departure TIMESTAMPTZ NOT NULL,
    scheduled_arrival TIMESTAMPTZ NOT NULL,
    actual_departure TIMESTAMPTZ,
    actual_arrival TIMESTAMPTZ,
    status VARCHAR(30) NOT NULL DEFAULT 'scheduled',
    aircraft_code VARCHAR(20),
    UNIQUE (flight_no, scheduled_departure),
    CHECK (scheduled_arrival > scheduled_departure)
);

-- 酒店产品表，一条产品代表一个可预订房型
CREATE TABLE IF NOT EXISTS hotel_products (
    product_id BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    location VARCHAR(200) NOT NULL,
    room_type VARCHAR(100) NOT NULL,
    price_tier VARCHAR(20) NOT NULL,
    default_checkin_date DATE,
    default_checkout_date DATE,
    max_guests INTEGER NOT NULL DEFAULT 2 CHECK (max_guests > 0),
    amenities JSONB NOT NULL DEFAULT '[]'::JSONB,
    CHECK (default_checkout_date IS NULL OR default_checkin_date IS NULL OR default_checkout_date > default_checkin_date),
    CHECK (jsonb_typeof(amenities) = 'array')
);

-- 租车产品表
CREATE TABLE IF NOT EXISTS car_products (
    product_id BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    location VARCHAR(200) NOT NULL,
    vehicle_class VARCHAR(100) NOT NULL,
    brand VARCHAR(100),
    model VARCHAR(100),
    seat_count INTEGER CHECK (seat_count > 0),
    price_tier VARCHAR(20) NOT NULL,
    default_start_date DATE,
    default_end_date DATE,
    CHECK (default_end_date IS NULL OR default_start_date IS NULL OR default_end_date > default_start_date)
);

-- 行程产品表
CREATE TABLE IF NOT EXISTS trip_products (
    product_id BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    location VARCHAR(200) NOT NULL,
    keywords TEXT,
    details TEXT NOT NULL,
    duration_minutes INTEGER CHECK (duration_minutes > 0)
);

-- 公共订单表
CREATE TABLE IF NOT EXISTS orders (
    id BIGSERIAL PRIMARY KEY,
    order_no VARCHAR(50) NOT NULL UNIQUE,
    user_id BIGINT NOT NULL REFERENCES users(id),
    supplier_id BIGINT NOT NULL REFERENCES suppliers(id),
    order_type VARCHAR(20) NOT NULL
        CHECK (order_type IN ('flight', 'hotel', 'car', 'trip')),
    total_amount_minor BIGINT NOT NULL DEFAULT 0
        CHECK (total_amount_minor >= 0),
    currency CHAR(3) NOT NULL DEFAULT 'CNY'
        CHECK (currency ~ '^[A-Z]{3}$'),
    status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'processing', 'confirmed', 'cancelled', 'failed')),
    supplier_confirmation_no VARCHAR(100),
    idempotency_key VARCHAR(150) NOT NULL,
    service_start_at TIMESTAMPTZ,
    service_end_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    confirmed_at TIMESTAMPTZ,
    cancelled_at TIMESTAMPTZ,
    UNIQUE (user_id, idempotency_key),
    CHECK (service_end_at IS NULL OR service_start_at IS NULL OR service_end_at > service_start_at)
);

-- 酒店订单表
CREATE TABLE IF NOT EXISTS hotel_orders (
    order_id BIGINT PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
    hotel_product_id BIGINT NOT NULL REFERENCES hotel_products(product_id),
    hotel_name VARCHAR(200) NOT NULL,
    room_type VARCHAR(100) NOT NULL,
    checkin_date DATE NOT NULL,
    checkout_date DATE NOT NULL,
    room_count INTEGER NOT NULL DEFAULT 1 CHECK (room_count > 0),
    adult_count INTEGER NOT NULL DEFAULT 1 CHECK (adult_count >= 0),
    child_count INTEGER NOT NULL DEFAULT 0 CHECK (child_count >= 0),
    guest_names JSONB NOT NULL DEFAULT '[]'::JSONB,
    special_requests TEXT,
    unit_amount_minor BIGINT NOT NULL CHECK (unit_amount_minor >= 0),
    total_amount_minor BIGINT NOT NULL CHECK (total_amount_minor >= 0),
    CHECK (checkout_date > checkin_date),
    CHECK (jsonb_typeof(guest_names) = 'array')
);

-- 租车订单表
CREATE TABLE IF NOT EXISTS car_orders (
    order_id BIGINT PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
    car_product_id BIGINT NOT NULL REFERENCES car_products(product_id),
    product_name VARCHAR(200) NOT NULL,
    pickup_location VARCHAR(200) NOT NULL,
    return_location VARCHAR(200) NOT NULL,
    pickup_at TIMESTAMPTZ NOT NULL,
    return_at TIMESTAMPTZ NOT NULL,
    driver_name VARCHAR(100) NOT NULL,
    driver_license_no VARCHAR(100),
    special_requests TEXT,
    unit_amount_minor BIGINT NOT NULL CHECK (unit_amount_minor >= 0),
    total_amount_minor BIGINT NOT NULL CHECK (total_amount_minor >= 0),
    CHECK (return_at > pickup_at)
);

-- 行程订单表
CREATE TABLE IF NOT EXISTS trip_orders (
    order_id BIGINT PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
    trip_product_id BIGINT NOT NULL REFERENCES trip_products(product_id),
    product_name VARCHAR(200) NOT NULL,
    visit_date DATE NOT NULL,
    participant_count INTEGER NOT NULL DEFAULT 1 CHECK (participant_count > 0),
    special_requests TEXT,
    unit_amount_minor BIGINT NOT NULL CHECK (unit_amount_minor >= 0),
    total_amount_minor BIGINT NOT NULL CHECK (total_amount_minor >= 0)
);

-- 航班订单表
CREATE TABLE IF NOT EXISTS flight_orders (
    order_id BIGINT PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
    contact_name VARCHAR(100) NOT NULL,
    contact_phone VARCHAR(50),
    contact_email VARCHAR(200),
    booking_reference VARCHAR(100),
    ticket_status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (ticket_status IN ('pending', 'issued', 'cancelled', 'failed'))
);

-- 航班订单航段表
CREATE TABLE IF NOT EXISTS flight_order_segments (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES flight_orders(order_id) ON DELETE CASCADE,
    segment_no INTEGER NOT NULL CHECK (segment_no > 0),
    flight_product_id BIGINT NOT NULL REFERENCES flight_products(product_id),
    flight_no VARCHAR(20) NOT NULL,
    departure_airport VARCHAR(10) NOT NULL,
    arrival_airport VARCHAR(10) NOT NULL,
    departure_at TIMESTAMPTZ NOT NULL,
    arrival_at TIMESTAMPTZ NOT NULL,
    cabin_class VARCHAR(30) NOT NULL,
    fare_conditions VARCHAR(100),
    amount_minor BIGINT NOT NULL CHECK (amount_minor >= 0),
    UNIQUE (order_id, segment_no),
    CHECK (arrival_at > departure_at)
);

-- 航班订单乘机人表
CREATE TABLE IF NOT EXISTS flight_order_passengers (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES flight_orders(order_id) ON DELETE CASCADE,
    passenger_ref VARCHAR(100),
    passenger_name VARCHAR(100) NOT NULL,
    passenger_type VARCHAR(20) NOT NULL DEFAULT 'adult'
        CHECK (passenger_type IN ('adult', 'child', 'infant')),
    document_type VARCHAR(30),
    document_no VARCHAR(100),
    ticket_no VARCHAR(100),
    seat_no VARCHAR(20),
    UNIQUE (order_id, passenger_ref)
);

-- 订单状态历史表
CREATE TABLE IF NOT EXISTS order_status_history (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    from_status VARCHAR(30),
    to_status VARCHAR(30) NOT NULL,
    reason TEXT,
    operator_type VARCHAR(20) NOT NULL DEFAULT 'system'
        CHECK (operator_type IN ('user', 'system', 'supplier', 'admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 供应商调用记录，用于下单、改期和取消的失败追踪与补偿。
CREATE TABLE IF NOT EXISTS supplier_booking_attempts (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    operation VARCHAR(20) NOT NULL
        CHECK (operation IN ('book', 'update', 'cancel')),
    status VARCHAR(20) NOT NULL DEFAULT 'processing'
        CHECK (status IN ('processing', 'succeeded', 'failed')),
    request_payload JSONB NOT NULL DEFAULT '{}'::JSONB,
    response_payload JSONB,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMPTZ
);

-- 用户会话表，替代本地 user_data JSON 文件。
CREATE TABLE IF NOT EXISTS user_sessions (
    session_id VARCHAR(150) PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    user_profile JSONB NOT NULL DEFAULT '{}'::JSONB,
    config JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 会话消息表，一行保存一轮用户消息和助手回复。
CREATE TABLE IF NOT EXISTS chat_history (
    id BIGSERIAL PRIMARY KEY,
    session_id VARCHAR(150) NOT NULL REFERENCES user_sessions(session_id) ON DELETE CASCADE,
    source_index INTEGER,
    user_message TEXT NOT NULL,
    ai_response TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (session_id, source_index)
);

-- 待审批动作表，同时保存 Web 和飞书审批状态。
CREATE TABLE IF NOT EXISTS pending_actions (
    id BIGSERIAL PRIMARY KEY,
    session_id VARCHAR(150) NOT NULL REFERENCES user_sessions(session_id) ON DELETE CASCADE,
    action JSONB NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'processing', 'approved', 'rejected', 'failed', 'cancelled')),
    decision VARCHAR(20) CHECK (decision IN ('approve', 'reject')),
    provider VARCHAR(20) NOT NULL DEFAULT 'web'
        CHECK (provider IN ('web', 'feishu')),
    external_instance_code VARCHAR(150),
    external_task_id VARCHAR(150),
    external_approver_user_id VARCHAR(150),
    external_approver_id_type VARCHAR(20),
    external_status VARCHAR(50),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMPTZ
);

ALTER TABLE pending_actions
    ADD COLUMN IF NOT EXISTS external_approver_user_id VARCHAR(150);
ALTER TABLE pending_actions
    ADD COLUMN IF NOT EXISTS external_approver_id_type VARCHAR(20);

-- 会话操作日志表。
CREATE TABLE IF NOT EXISTS operation_logs (
    id BIGSERIAL PRIMARY KEY,
    session_id VARCHAR(150) NOT NULL REFERENCES user_sessions(session_id) ON DELETE CASCADE,
    source_index INTEGER,
    log_type VARCHAR(50) NOT NULL,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (session_id, source_index)
);

-- 常用查询索引
CREATE INDEX IF NOT EXISTS idx_products_supplier_type
    ON products(supplier_id, product_type);
CREATE INDEX IF NOT EXISTS idx_products_active
    ON products(product_type, active);
CREATE INDEX IF NOT EXISTS idx_flight_products_route_time
    ON flight_products(departure_airport, arrival_airport, scheduled_departure);
CREATE INDEX IF NOT EXISTS idx_hotel_products_location
    ON hotel_products(location);
CREATE INDEX IF NOT EXISTS idx_car_products_location
    ON car_products(location);
CREATE INDEX IF NOT EXISTS idx_trip_products_location
    ON trip_products(location);
CREATE INDEX IF NOT EXISTS idx_orders_user_created
    ON orders(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_orders_status
    ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_supplier_confirmation
    ON orders(supplier_id, supplier_confirmation_no);
CREATE INDEX IF NOT EXISTS idx_order_status_history_order
    ON order_status_history(order_id, created_at);
CREATE INDEX IF NOT EXISTS idx_supplier_booking_attempts_order
    ON supplier_booking_attempts(order_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_history_session_created
    ON chat_history(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_pending_actions_session_status
    ON pending_actions(session_id, status, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pending_actions_external_instance
    ON pending_actions(external_instance_code)
    WHERE external_instance_code IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_operation_logs_session_created
    ON operation_logs(session_id, created_at);
-- 自动维护 updated_at
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_suppliers_set_updated_at ON suppliers;
CREATE TRIGGER trg_suppliers_set_updated_at
BEFORE UPDATE ON suppliers
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_products_set_updated_at ON products;
CREATE TRIGGER trg_products_set_updated_at
BEFORE UPDATE ON products
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_orders_set_updated_at ON orders;
CREATE TRIGGER trg_orders_set_updated_at
BEFORE UPDATE ON orders
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_user_sessions_set_updated_at ON user_sessions;
CREATE TRIGGER trg_user_sessions_set_updated_at
BEFORE UPDATE ON user_sessions
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_pending_actions_set_updated_at ON pending_actions;
CREATE TRIGGER trg_pending_actions_set_updated_at
BEFORE UPDATE ON pending_actions
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- 将旧 Demo 供应商迁移为 PostgreSQL 本地供应商。
UPDATE suppliers SET code = 'DB_FLIGHT', name = '本地航班供应商'
WHERE code = 'MOCK_FLIGHT';
UPDATE suppliers SET code = 'DB_HOTEL', name = '本地酒店供应商'
WHERE code = 'MOCK_HOTEL';
UPDATE suppliers SET code = 'DB_CAR', name = '本地租车供应商'
WHERE code = 'MOCK_CAR';
UPDATE suppliers SET code = 'DB_TRIP', name = '本地行程供应商'
WHERE code = 'MOCK_TRIP';

-- 初始价格写入产品表，后续可直接在 PostgreSQL 中按产品调整。
UPDATE products
SET base_amount_minor = CASE product_type
    WHEN 'flight' THEN 68000
    WHEN 'hotel' THEN 39900
    WHEN 'car' THEN 29900
    WHEN 'trip' THEN 9900
END
WHERE base_amount_minor = 0;

COMMIT;
