-- =============================================================================
-- Enterprise Semantic LLM Agent — Example Database Schema
-- Domain: Retail
-- =============================================================================

CREATE DATABASE IF NOT EXISTS demo CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE demo;

-- -----------------------------------------------------------------------------
-- customers
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS customers (
    id         INT          NOT NULL AUTO_INCREMENT,
    name       VARCHAR(100) NOT NULL,
    email      VARCHAR(200)          DEFAULT NULL,
    phone      VARCHAR(30)           DEFAULT NULL,
    city       VARCHAR(100)          DEFAULT NULL,
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- -----------------------------------------------------------------------------
-- products
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS products (
    id             INT            NOT NULL AUTO_INCREMENT,
    name           VARCHAR(200)   NOT NULL,
    category       VARCHAR(100)           DEFAULT NULL,
    price          DECIMAL(12, 2) NOT NULL,
    stock_quantity INT            NOT NULL DEFAULT 0,
    created_at     DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- -----------------------------------------------------------------------------
-- orders
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS orders (
    id           INT            NOT NULL AUTO_INCREMENT,
    customer_id  INT            NOT NULL,
    status       VARCHAR(20)    NOT NULL DEFAULT 'pending'
                     COMMENT 'pending / paid / shipped / completed / cancelled',
    total_amount DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    created_at   DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME                DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customers (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- -----------------------------------------------------------------------------
-- order_items
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS order_items (
    id         INT            NOT NULL AUTO_INCREMENT,
    order_id   INT            NOT NULL,
    product_id INT            NOT NULL,
    quantity   INT            NOT NULL DEFAULT 1,
    unit_price DECIMAL(12, 2) NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_items_order   FOREIGN KEY (order_id)   REFERENCES orders   (id),
    CONSTRAINT fk_items_product FOREIGN KEY (product_id) REFERENCES products (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- =============================================================================
-- Sample Data
-- =============================================================================

INSERT INTO customers (name, email, phone, city) VALUES
    ('张三',   'zhangsan@example.com', '13800000001', '上海'),
    ('李四',   'lisi@example.com',     '13800000002', '北京'),
    ('王五',   'wangwu@example.com',   '13800000003', '广州'),
    ('赵六',   'zhaoliu@example.com',  '13800000004', '深圳'),
    ('陈七',   'chenqi@example.com',   '13800000005', '成都');

INSERT INTO products (name, category, price, stock_quantity) VALUES
    ('无线蓝牙耳机',   '电子产品', 299.00,  120),
    ('机械键盘',       '电子产品', 499.00,   80),
    ('人体工学椅',     '家居办公', 1299.00,  30),
    ('保温水杯',       '生活用品',  89.00,  300),
    ('运动跑鞋',       '服装鞋帽', 359.00,   60),
    ('智能手环',       '电子产品', 199.00,  150),
    ('办公桌垫',       '家居办公',  49.00,  500),
    ('蓝牙音箱',       '电子产品', 399.00,   90);

INSERT INTO orders (customer_id, status, total_amount, created_at) VALUES
    (1, 'completed', 598.00,  '2026-01-05 10:00:00'),
    (1, 'paid',      499.00,  '2026-02-10 14:30:00'),
    (2, 'completed', 1388.00, '2026-01-15 09:00:00'),
    (2, 'shipped',   359.00,  '2026-02-20 16:00:00'),
    (3, 'completed', 288.00,  '2026-01-20 11:00:00'),
    (3, 'cancelled', 199.00,  '2026-02-25 08:00:00'),
    (4, 'paid',      1299.00, '2026-03-01 13:00:00'),
    (5, 'completed', 448.00,  '2026-02-05 10:30:00'),
    (5, 'completed', 399.00,  '2026-02-28 15:00:00');

INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES
    -- 订单1: 2x耳机
    (1, 1, 2, 299.00),
    -- 订单2: 1x键盘
    (2, 2, 1, 499.00),
    -- 订单3: 1x人体工学椅 + 1x保温水杯
    (3, 3, 1, 1299.00),
    (3, 4, 1,  89.00),
    -- 订单4: 1x跑鞋
    (4, 5, 1, 359.00),
    -- 订单5: 1x智能手环 + 2x桌垫
    (5, 6, 1, 199.00),
    (5, 7, 2,  49.00),
    -- 订单6: 1x智能手环(cancelled)
    (6, 6, 1, 199.00),
    -- 订单7: 1x人体工学椅
    (7, 3, 1, 1299.00),
    -- 订单8: 1x耳机 + 1x桌垫 × 3
    (8, 1, 1, 299.00),
    (8, 7, 3,  49.00),
    -- 订单9: 1x蓝牙音箱
    (9, 8, 1, 399.00);
