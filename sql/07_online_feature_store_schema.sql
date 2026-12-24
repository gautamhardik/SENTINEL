-- Online history store, schema version 2. For reference only: the application creates and upgrades it itself,
-- see src/fraud_detection/history/database.py.

CREATE TABLE IF NOT EXISTS schema_version (
    version INT PRIMARY KEY,
    description VARCHAR(255) NOT NULL,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE SEQUENCE IF NOT EXISTS transaction_history_seq;

CREATE TABLE IF NOT EXISTS transaction_history (
    transaction_key VARCHAR(100) PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    from_account VARCHAR(100) NOT NULL,
    to_account VARCHAR(100) NOT NULL,
    from_bank VARCHAR(100) NOT NULL,
    to_bank VARCHAR(100) NOT NULL,
    amount_paid DOUBLE PRECISION NOT NULL,
    amount_received DOUBLE PRECISION NOT NULL,
    payment_format VARCHAR(50) NOT NULL,
    payment_currency VARCHAR(10) NOT NULL,
    receiving_currency VARCHAR(10) NOT NULL,
    is_laundering INT DEFAULT 0 NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    seq BIGINT DEFAULT nextval('transaction_history_seq'),  -- order of arrival
    population_before TEXT  -- totals this transaction was scored with (JSON)
);

CREATE TABLE IF NOT EXISTS population_stats (
    dimension VARCHAR(20) NOT NULL,
    item VARCHAR(100) NOT NULL,
    tx_count BIGINT NOT NULL,
    amount_sum DOUBLE PRECISION NOT NULL,
    amount_sum_sq DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (dimension, item)
);

CREATE INDEX IF NOT EXISTS idx_tx_from_acct_seq ON transaction_history (from_account, seq);
CREATE INDEX IF NOT EXISTS idx_tx_to_acct_seq ON transaction_history (to_account, seq);
