SET search_path TO travel, public;

SELECT
    passenger.ticket_no,
    flight_order.booking_reference AS book_ref,
    segment.flight_product_id AS flight_id,
    segment.flight_no,
    segment.departure_airport,
    segment.arrival_airport,
    segment.departure_at AS scheduled_departure,
    segment.arrival_at AS scheduled_arrival,
    passenger.seat_no,
    segment.fare_conditions
FROM orders order_record
JOIN users app_user ON app_user.id = order_record.user_id
JOIN flight_orders flight_order ON flight_order.order_id = order_record.id
JOIN flight_order_segments segment ON segment.order_id = order_record.id
JOIN flight_order_passengers passenger ON passenger.order_id = order_record.id
WHERE app_user.passenger_id = '5102 899977'
  AND order_record.status = 'confirmed';
