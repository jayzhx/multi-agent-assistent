-- 将 Demo 兼容表迁移到统一商品与订单结构。
BEGIN;

CREATE SCHEMA IF NOT EXISTS travel;
SET LOCAL search_path TO travel;

LOCK TABLE public.users, public.suppliers, public.products, public.flight_products,
    public.hotel_products, public.car_products, public.trip_products,
    public.orders, public.flight_orders, public.flight_order_segments,
    public.flight_order_passengers, public.hotel_orders, public.car_orders,
    public.trip_orders, public.order_status_history, public.supplier_booking_attempts,
    public.user_sessions, public.chat_history, public.pending_actions,
    public.operation_logs, public.flights, public.tickets, public.ticket_flights,
    public.boarding_passes, public.hotels, public.car_rentals,
    public.trip_recommendations IN ACCESS EXCLUSIVE MODE;

TRUNCATE TABLE operation_logs, pending_actions, chat_history, user_sessions,
    supplier_booking_attempts, order_status_history, trip_orders, car_orders,
    hotel_orders, flight_order_passengers, flight_order_segments, flight_orders,
    trip_products, car_products, hotel_products, flight_products, orders,
    products, suppliers, users RESTART IDENTITY CASCADE;

INSERT INTO users SELECT * FROM public.users;
INSERT INTO suppliers SELECT * FROM public.suppliers;
INSERT INTO products SELECT * FROM public.products;
INSERT INTO flight_products SELECT * FROM public.flight_products;
INSERT INTO hotel_products (
    product_id, location, room_type, price_tier,
    max_guests, amenities
)
SELECT
    product_id, location, room_type, price_tier,
    max_guests, amenities
FROM public.hotel_products;
INSERT INTO car_products (
    product_id, location, vehicle_class, brand,
    model, seat_count, price_tier
)
SELECT
    product_id, location, vehicle_class, brand,
    model, seat_count, price_tier
FROM public.car_products;
INSERT INTO trip_products SELECT * FROM public.trip_products;
INSERT INTO orders SELECT * FROM public.orders;
INSERT INTO flight_orders SELECT * FROM public.flight_orders;
INSERT INTO flight_order_segments SELECT * FROM public.flight_order_segments;
INSERT INTO flight_order_passengers SELECT * FROM public.flight_order_passengers;
INSERT INTO hotel_orders SELECT * FROM public.hotel_orders;
INSERT INTO car_orders SELECT * FROM public.car_orders;
INSERT INTO trip_orders SELECT * FROM public.trip_orders;
INSERT INTO order_status_history SELECT * FROM public.order_status_history;
INSERT INTO supplier_booking_attempts SELECT * FROM public.supplier_booking_attempts;
INSERT INTO user_sessions SELECT * FROM public.user_sessions;
INSERT INTO chat_history SELECT * FROM public.chat_history;
INSERT INTO pending_actions (
    id, session_id, action, status, decision, provider,
    external_instance_code, external_task_id, external_approver_user_id,
    external_approver_id_type, external_status, error_message,
    created_at, updated_at, resolved_at
)
SELECT
    id, session_id, action, status, decision, provider,
    external_instance_code, external_task_id, external_approver_user_id,
    external_approver_id_type, external_status, error_message,
    created_at, updated_at, resolved_at
FROM public.pending_actions;
INSERT INTO operation_logs SELECT * FROM public.operation_logs;

DO $$
BEGIN
    PERFORM setval(
        pg_get_serial_sequence('users', 'id'),
        COALESCE((SELECT MAX(id) FROM users), 1),
        EXISTS (SELECT 1 FROM users)
    );
    PERFORM setval(
        pg_get_serial_sequence('suppliers', 'id'),
        COALESCE((SELECT MAX(id) FROM suppliers), 1),
        EXISTS (SELECT 1 FROM suppliers)
    );
    PERFORM setval(
        pg_get_serial_sequence('products', 'id'),
        COALESCE((SELECT MAX(id) FROM products), 1),
        EXISTS (SELECT 1 FROM products)
    );
    PERFORM setval(
        pg_get_serial_sequence('orders', 'id'),
        COALESCE((SELECT MAX(id) FROM orders), 1),
        EXISTS (SELECT 1 FROM orders)
    );
    PERFORM setval(
        pg_get_serial_sequence('flight_order_segments', 'id'),
        COALESCE((SELECT MAX(id) FROM flight_order_segments), 1),
        EXISTS (SELECT 1 FROM flight_order_segments)
    );
    PERFORM setval(
        pg_get_serial_sequence('flight_order_passengers', 'id'),
        COALESCE((SELECT MAX(id) FROM flight_order_passengers), 1),
        EXISTS (SELECT 1 FROM flight_order_passengers)
    );
    PERFORM setval(
        pg_get_serial_sequence('order_status_history', 'id'),
        COALESCE((SELECT MAX(id) FROM order_status_history), 1),
        EXISTS (SELECT 1 FROM order_status_history)
    );
    PERFORM setval(
        pg_get_serial_sequence('supplier_booking_attempts', 'id'),
        COALESCE((SELECT MAX(id) FROM supplier_booking_attempts), 1),
        EXISTS (SELECT 1 FROM supplier_booking_attempts)
    );
    PERFORM setval(
        pg_get_serial_sequence('chat_history', 'id'),
        COALESCE((SELECT MAX(id) FROM chat_history), 1),
        EXISTS (SELECT 1 FROM chat_history)
    );
    PERFORM setval(
        pg_get_serial_sequence('pending_actions', 'id'),
        COALESCE((SELECT MAX(id) FROM pending_actions), 1),
        EXISTS (SELECT 1 FROM pending_actions)
    );
    PERFORM setval(
        pg_get_serial_sequence('operation_logs', 'id'),
        COALESCE((SELECT MAX(id) FROM operation_logs), 1),
        EXISTS (SELECT 1 FROM operation_logs)
    );
END;
$$;

ALTER TABLE hotel_products
    ADD COLUMN IF NOT EXISTS default_checkin_date DATE;
ALTER TABLE hotel_products
    ADD COLUMN IF NOT EXISTS default_checkout_date DATE;
ALTER TABLE car_products
    ADD COLUMN IF NOT EXISTS default_start_date DATE;
ALTER TABLE car_products
    ADD COLUMN IF NOT EXISTS default_end_date DATE;

UPDATE flight_products fp
SET flight_no = legacy.flight_no,
    departure_airport = legacy.departure_airport,
    arrival_airport = legacy.arrival_airport,
    scheduled_departure = legacy.scheduled_departure,
    scheduled_arrival = legacy.scheduled_arrival,
    actual_departure = legacy.actual_departure,
    actual_arrival = legacy.actual_arrival,
    status = lower(legacy.status),
    aircraft_code = legacy.aircraft_code
FROM products p
JOIN public.flights legacy
  ON p.external_product_id = 'legacy-flight-' || legacy.flight_id
WHERE fp.product_id = p.id
  AND p.product_type = 'flight';

UPDATE products p
SET name = legacy.name
FROM public.hotels legacy
WHERE p.product_type = 'hotel'
  AND p.external_product_id = 'legacy-hotel-' || legacy.id;

UPDATE hotel_products hp
SET location = legacy.location,
    price_tier = legacy.price_tier,
    default_checkin_date = legacy.checkin_date,
    default_checkout_date = legacy.checkout_date
FROM products p
JOIN public.hotels legacy
  ON p.external_product_id = 'legacy-hotel-' || legacy.id
WHERE hp.product_id = p.id
  AND p.product_type = 'hotel';

UPDATE products p
SET name = legacy.name
FROM public.car_rentals legacy
WHERE p.product_type = 'car'
  AND p.external_product_id = 'legacy-car-' || legacy.id;

UPDATE car_products cp
SET location = legacy.location,
    price_tier = legacy.price_tier,
    default_start_date = legacy.start_date,
    default_end_date = legacy.end_date
FROM products p
JOIN public.car_rentals legacy
  ON p.external_product_id = 'legacy-car-' || legacy.id
WHERE cp.product_id = p.id
  AND p.product_type = 'car';

UPDATE products p
SET name = legacy.name
FROM public.trip_recommendations legacy
WHERE p.product_type = 'trip'
  AND p.external_product_id = 'legacy-trip-' || legacy.id;

UPDATE trip_products tp
SET location = legacy.location,
    keywords = legacy.keywords,
    details = COALESCE(legacy.details, '')
FROM products p
JOIN public.trip_recommendations legacy
  ON p.external_product_id = 'legacy-trip-' || legacy.id
WHERE tp.product_id = p.id
  AND p.product_type = 'trip';

DO $$
DECLARE
    missing_count INTEGER;
BEGIN
    SELECT
        (SELECT COUNT(*) FROM public.flights legacy
         WHERE NOT EXISTS (
             SELECT 1 FROM products p
             JOIN flight_products fp ON fp.product_id = p.id
             WHERE p.product_type = 'flight'
               AND p.external_product_id = 'legacy-flight-' || legacy.flight_id
         ))
      + (SELECT COUNT(*) FROM public.hotels legacy
         WHERE NOT EXISTS (
             SELECT 1 FROM products p
             JOIN hotel_products hp ON hp.product_id = p.id
             WHERE p.product_type = 'hotel'
               AND p.external_product_id = 'legacy-hotel-' || legacy.id
         ))
      + (SELECT COUNT(*) FROM public.car_rentals legacy
         WHERE NOT EXISTS (
             SELECT 1 FROM products p
             JOIN car_products cp ON cp.product_id = p.id
             WHERE p.product_type = 'car'
               AND p.external_product_id = 'legacy-car-' || legacy.id
         ))
      + (SELECT COUNT(*) FROM public.trip_recommendations legacy
         WHERE NOT EXISTS (
             SELECT 1 FROM products p
             JOIN trip_products tp ON tp.product_id = p.id
             WHERE p.product_type = 'trip'
               AND p.external_product_id = 'legacy-trip-' || legacy.id
         ))
    INTO missing_count;

    IF missing_count <> 0 THEN
        RAISE EXCEPTION '存在 % 条旧商品未映射到统一商品结构', missing_count;
    END IF;
END;
$$;

-- 旧票务乘机人没有登录账号，创建不可登录的历史用户以承接正式订单。
INSERT INTO users (username, password_hash, passenger_id)
SELECT DISTINCT
    'legacy-ticket-' || substr(md5(t.passenger_id), 1, 12),
    'disabled',
    t.passenger_id
FROM public.tickets t
WHERE NOT EXISTS (
    SELECT 1 FROM users u WHERE u.passenger_id = t.passenger_id
);

INSERT INTO orders (
    order_no, user_id, supplier_id, order_type, total_amount_minor,
    currency, status, supplier_confirmation_no, idempotency_key,
    service_start_at, service_end_at, confirmed_at
)
SELECT
    'LEGACY-' || upper(substr(md5(t.ticket_no || ':' || tf.flight_id), 1, 16)),
    u.id,
    p.supplier_id,
    'flight',
    p.base_amount_minor,
    p.currency,
    'confirmed',
    t.book_ref,
    'legacy-ticket:' || md5(t.ticket_no || ':' || tf.flight_id),
    fp.scheduled_departure,
    fp.scheduled_arrival,
    CURRENT_TIMESTAMP
FROM public.tickets t
JOIN public.ticket_flights tf ON tf.ticket_no = t.ticket_no
JOIN users u ON u.passenger_id = t.passenger_id
JOIN products p
  ON p.product_type = 'flight'
 AND p.external_product_id = 'legacy-flight-' || tf.flight_id
JOIN flight_products fp ON fp.product_id = p.id
ON CONFLICT (user_id, idempotency_key) DO NOTHING;

INSERT INTO flight_orders (
    order_id, contact_name, booking_reference, ticket_status
)
SELECT o.id, u.username, t.book_ref, 'issued'
FROM public.tickets t
JOIN public.ticket_flights tf ON tf.ticket_no = t.ticket_no
JOIN users u ON u.passenger_id = t.passenger_id
JOIN orders o
  ON o.user_id = u.id
 AND o.idempotency_key = 'legacy-ticket:' || md5(t.ticket_no || ':' || tf.flight_id)
ON CONFLICT (order_id) DO NOTHING;

INSERT INTO flight_order_segments (
    order_id, segment_no, flight_product_id, flight_no,
    departure_airport, arrival_airport, departure_at, arrival_at,
    cabin_class, fare_conditions, amount_minor
)
SELECT
    o.id, 1, p.id, fp.flight_no,
    fp.departure_airport, fp.arrival_airport,
    fp.scheduled_departure, fp.scheduled_arrival,
    tf.fare_conditions, tf.fare_conditions, p.base_amount_minor
FROM public.tickets t
JOIN public.ticket_flights tf ON tf.ticket_no = t.ticket_no
JOIN users u ON u.passenger_id = t.passenger_id
JOIN orders o
  ON o.user_id = u.id
 AND o.idempotency_key = 'legacy-ticket:' || md5(t.ticket_no || ':' || tf.flight_id)
JOIN products p
  ON p.product_type = 'flight'
 AND p.external_product_id = 'legacy-flight-' || tf.flight_id
JOIN flight_products fp ON fp.product_id = p.id
ON CONFLICT (order_id, segment_no) DO NOTHING;

INSERT INTO flight_order_passengers (
    order_id, passenger_ref, passenger_name, ticket_no, seat_no
)
SELECT
    o.id, t.passenger_id, u.username, t.ticket_no, bp.seat_no
FROM public.tickets t
JOIN public.ticket_flights tf ON tf.ticket_no = t.ticket_no
JOIN users u ON u.passenger_id = t.passenger_id
JOIN orders o
  ON o.user_id = u.id
 AND o.idempotency_key = 'legacy-ticket:' || md5(t.ticket_no || ':' || tf.flight_id)
LEFT JOIN public.boarding_passes bp
  ON bp.ticket_no = tf.ticket_no
 AND bp.flight_id = tf.flight_id
ON CONFLICT (order_id, passenger_ref) DO UPDATE SET
    ticket_no = EXCLUDED.ticket_no,
    seat_no = EXCLUDED.seat_no;

INSERT INTO order_status_history (
    order_id, from_status, to_status, reason, operator_type
)
SELECT o.id, NULL, 'confirmed', '旧票务数据迁移', 'system'
FROM orders o
WHERE o.idempotency_key LIKE 'legacy-ticket:%'
  AND NOT EXISTS (
      SELECT 1 FROM order_status_history history
      WHERE history.order_id = o.id
        AND history.to_status = 'confirmed'
  );

DO $$
DECLARE
    unmapped_ticket_count INTEGER;
    unmapped_booking_count INTEGER;
BEGIN
    SELECT COUNT(*)
    INTO unmapped_ticket_count
    FROM public.tickets t
    JOIN public.ticket_flights tf ON tf.ticket_no = t.ticket_no
    WHERE NOT EXISTS (
        SELECT 1
        FROM users u
        JOIN orders o ON o.user_id = u.id
        JOIN flight_orders fo ON fo.order_id = o.id
        JOIN flight_order_segments fos ON fos.order_id = o.id
        JOIN flight_order_passengers fop ON fop.order_id = o.id
        WHERE u.passenger_id = t.passenger_id
          AND o.idempotency_key = 'legacy-ticket:' || md5(t.ticket_no || ':' || tf.flight_id)
          AND fop.ticket_no = t.ticket_no
    );

    SELECT
        (SELECT COUNT(*) FROM public.hotels legacy
         WHERE legacy.booked
           AND NOT EXISTS (
               SELECT 1
               FROM products p
               JOIN hotel_orders detail ON detail.hotel_product_id = p.id
               JOIN orders o ON o.id = detail.order_id
               JOIN users u ON u.id = o.user_id
               WHERE p.external_product_id = 'legacy-hotel-' || legacy.id
                 AND o.status IN ('pending', 'processing', 'confirmed')
                 AND u.passenger_id = legacy.owner_passenger_id
                 AND detail.checkin_date = legacy.checkin_date
                 AND detail.checkout_date = legacy.checkout_date
           ))
      + (SELECT COUNT(*) FROM public.car_rentals legacy
         WHERE legacy.booked
           AND NOT EXISTS (
               SELECT 1
               FROM products p
               JOIN car_orders detail ON detail.car_product_id = p.id
               JOIN orders o ON o.id = detail.order_id
               JOIN users u ON u.id = o.user_id
               WHERE p.external_product_id = 'legacy-car-' || legacy.id
                 AND o.status IN ('pending', 'processing', 'confirmed')
                 AND u.passenger_id = legacy.owner_passenger_id
           ))
      + (SELECT COUNT(*) FROM public.trip_recommendations legacy
         WHERE legacy.booked
           AND NOT EXISTS (
               SELECT 1
               FROM products p
               JOIN trip_orders detail ON detail.trip_product_id = p.id
               JOIN orders o ON o.id = detail.order_id
               WHERE p.external_product_id = 'legacy-trip-' || legacy.id
                 AND o.status IN ('pending', 'processing', 'confirmed')
           ))
    INTO unmapped_booking_count;

    IF unmapped_ticket_count <> 0 THEN
        RAISE EXCEPTION '存在 % 条旧票务记录未迁移', unmapped_ticket_count;
    END IF;
    IF unmapped_booking_count <> 0 THEN
        RAISE EXCEPTION '存在 % 条旧占用记录未迁移', unmapped_booking_count;
    END IF;
END;
$$;

-- public 下的旧 Demo 表继续保留，便于回溯核对；应用切换到 travel schema 后不再读取它们。

COMMIT;
