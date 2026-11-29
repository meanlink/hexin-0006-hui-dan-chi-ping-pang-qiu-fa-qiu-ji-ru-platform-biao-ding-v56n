CREATE TABLE IF NOT EXISTS lesson_slots (
    code VARCHAR(18) PRIMARY KEY,
    lesson_date DATE NOT NULL,
    period VARCHAR(10) NOT NULL CHECK (period IN ('one','two','three','four')),
    slot_label VARCHAR(20) NOT NULL,
    machine_holder_code VARCHAR(20),
    dispatched_at TIMESTAMP NULL,
    UNIQUE KEY uq_lesson_slot (lesson_date, period)
);

CREATE TABLE IF NOT EXISTS practice_orders (
    code VARCHAR(20) PRIMARY KEY,
    slot_code VARCHAR(18) NOT NULL,
    seq INT NOT NULL,
    training_group VARCHAR(50) NOT NULL,
    mount_point VARCHAR(10) NOT NULL CHECK (mount_point IN ('left','center','right')),
    feed VARCHAR(12) NOT NULL CHECK (feed IN ('flat','topspin')),
    zone_sequence VARCHAR(200) NOT NULL,
    state VARCHAR(12) NOT NULL CHECK (state IN ('queued','blocked','scheduled')),
    move_count INT NOT NULL DEFAULT 0 CHECK (move_count >= 0),
    blocked_zones VARCHAR(200) NOT NULL DEFAULT '',
    note VARCHAR(255) NOT NULL DEFAULT '',
    submitted_by VARCHAR(150) NOT NULL,
    submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    scheduled_at TIMESTAMP NULL,
    UNIQUE KEY uq_order_seq (slot_code, seq),
    FOREIGN KEY (slot_code) REFERENCES lesson_slots(code)
);

CREATE TABLE IF NOT EXISTS practice_order_steps (
    order_code VARCHAR(20) NOT NULL,
    step_no INT NOT NULL CHECK (step_no >= 1),
    zone_code VARCHAR(15) NOT NULL,
    profile_code VARCHAR(20) NOT NULL,
    rpm INT NOT NULL,
    tilt DOUBLE NOT NULL,
    mount_point VARCHAR(10) NOT NULL,
    feed VARCHAR(12) NOT NULL,
    PRIMARY KEY (order_code, step_no),
    FOREIGN KEY (order_code) REFERENCES practice_orders(code),
    FOREIGN KEY (zone_code) REFERENCES court_zones(code),
    FOREIGN KEY (profile_code) REFERENCES dial_profiles(code)
);
