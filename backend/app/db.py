import csv
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor

from app.core.config import ML_DIR, POSTGRES_CONFIG
from app.core.security import generate_account_number, hash_secret


def dict_from_row(row: dict | None) -> dict | None:
    return dict(row) if row else None


@contextmanager
def get_connection():
    connection = psycopg2.connect(**POSTGRES_CONFIG)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def normalize_query(query: str) -> str:
    return query.replace('?', '%s')


def fetch_one(query: str, params: tuple = ()) -> dict | None:
    with get_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(normalize_query(query), params)
            row = cursor.fetchone()
    return dict_from_row(row)


def fetch_all(query: str, params: tuple = ()) -> list[dict]:
    with get_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(normalize_query(query), params)
            rows = cursor.fetchall()
    return [dict(row) for row in rows]


def execute(query: str, params: tuple = ()) -> int:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(normalize_query(query), params)
            if cursor.description:
                row = cursor.fetchone()
                return int(row[0]) if row else 0
            return 0


def init_db() -> None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                '''
                CREATE TABLE IF NOT EXISTS users (
                    id BIGSERIAL PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    first_name TEXT NOT NULL,
                    last_name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    phone TEXT NOT NULL,
                    account_number TEXT NOT NULL UNIQUE,
                    balance NUMERIC(14, 2) NOT NULL DEFAULT 0,
                    pin_hash TEXT,
                    role TEXT NOT NULL DEFAULT 'customer',
                    is_active BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMP NOT NULL,
                    updated_at TIMESTAMP NOT NULL
                );

                CREATE TABLE IF NOT EXISTS transactions (
                    transaction_id BIGSERIAL PRIMARY KEY,
                    sender_user_id BIGINT NOT NULL,
                    receiver_user_id BIGINT,
                    receiver_account_number TEXT,
                    amount NUMERIC(14, 2) NOT NULL,
                    transaction_type TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'completed',
                    created_at TIMESTAMP NOT NULL,
                    FOREIGN KEY(sender_user_id) REFERENCES users(id) ON DELETE CASCADE,
                    FOREIGN KEY(receiver_user_id) REFERENCES users(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    notification_id BIGSERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    type TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    message TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TIMESTAMP NOT NULL,
                    sent_at TIMESTAMP,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS support_tickets (
                    ticket_id BIGSERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    ticket_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    description TEXT NOT NULL,
                    logs_id TEXT,
                    created_at TIMESTAMP NOT NULL,
                    updated_at TIMESTAMP NOT NULL,
                    resolved_at TIMESTAMP,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS chatbot_logs (
                    logs_id TEXT PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    user_input TEXT NOT NULL,
                    bot_response TEXT NOT NULL,
                    created_at TIMESTAMP NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS bank_policies (
                    sn BIGINT PRIMARY KEY,
                    policy_type TEXT NOT NULL,
                    policy_topic TEXT NOT NULL,
                    policy_description TEXT NOT NULL
                );
                '''
            )
            cursor.execute(
                '''
                CREATE SEQUENCE IF NOT EXISTS bank_policies_sn_seq;
                ALTER SEQUENCE bank_policies_sn_seq OWNED BY bank_policies.sn;
                SELECT setval(
                    'bank_policies_sn_seq',
                    COALESCE((SELECT MAX(sn) FROM bank_policies), 1),
                    (SELECT COUNT(*) > 0 FROM bank_policies)
                );
                ALTER TABLE bank_policies ALTER COLUMN sn SET DEFAULT nextval('bank_policies_sn_seq');
                '''
            )


def _table_exists(cursor, table_name: str) -> bool:
    cursor.execute(
        '''
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
        )
        ''',
        (table_name,),
    )
    row = cursor.fetchone()
    if isinstance(row, dict):
        return bool(row['exists'])
    return bool(row[0])


def _table_count(cursor, table_name: str) -> int:
    cursor.execute(f'SELECT COUNT(*) FROM {table_name}')
    row = cursor.fetchone()
    if isinstance(row, dict):
        return int(row['count'])
    return int(row[0])


def _sync_sequence(cursor, table_name: str, column_name: str) -> None:
    cursor.execute(
        f'''
        SELECT setval(
            pg_get_serial_sequence(%s, %s),
            COALESCE((SELECT MAX({column_name}) FROM {table_name}), 1),
            (SELECT COUNT(*) > 0 FROM {table_name})
        )
        ''',
        (table_name, column_name),
    )


def migrate_legacy_tables() -> None:
    with get_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            legacy_users_exists = _table_exists(cursor, 'Users')
            legacy_policies_exists = _table_exists(cursor, 'Bank_Policies')
            legacy_transactions_exists = _table_exists(cursor, 'Transactions')
            legacy_tickets_exists = _table_exists(cursor, 'Support_tickets')
            legacy_notifications_exists = _table_exists(cursor, 'Notifications')
            legacy_logs_exists = _table_exists(cursor, 'Chatbot_logs')

            if legacy_users_exists and _table_count(cursor, 'users') == 0:
                cursor.execute(
                    '''
                    SELECT
                        user_id,
                        username,
                        password_hash,
                        full_name,
                        email,
                        phone_number,
                        account_number,
                        balance,
                        transaction_pin_hash,
                        role,
                        is_active,
                        created_at,
                        updated_at
                    FROM "Users"
                    ORDER BY user_id ASC
                    '''
                )
                for row in cursor.fetchall():
                    full_name = (row['full_name'] or '').strip()
                    parts = full_name.split(None, 1) if full_name else []
                    first_name = parts[0] if parts else row['username']
                    last_name = parts[1] if len(parts) > 1 else ''
                    cursor.execute(
                        '''
                        INSERT INTO users (
                            id, username, password_hash, first_name, last_name, email, phone,
                            account_number, balance, pin_hash, role, is_active, created_at, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (id) DO NOTHING
                        ''',
                        (
                            row['user_id'],
                            row['username'],
                            row['password_hash'],
                            first_name,
                            last_name,
                            row['email'],
                            row['phone_number'],
                            row['account_number'],
                            row['balance'],
                            row['transaction_pin_hash'],
                            row['role'],
                            row['is_active'],
                            row['created_at'],
                            row['updated_at'],
                        ),
                    )
                _sync_sequence(cursor, 'users', 'id')

            if legacy_policies_exists and _table_count(cursor, 'bank_policies') == 0:
                cursor.execute(
                    '''
                    INSERT INTO bank_policies (sn, policy_type, policy_topic, policy_description)
                    SELECT sn, policy_type, policy_topic, policy_description
                    FROM "Bank_Policies"
                    ON CONFLICT (sn) DO NOTHING
                    '''
                )
                _sync_sequence(cursor, 'bank_policies', 'sn')

            if legacy_transactions_exists and _table_count(cursor, 'transactions') == 0:
                cursor.execute(
                    '''
                    INSERT INTO transactions (
                        transaction_id, sender_user_id, receiver_user_id, receiver_account_number,
                        amount, transaction_type, status, created_at
                    )
                    SELECT
                        transaction_id, sender_user_id, receiver_user_id, receiver_account_number,
                        amount, transaction_type, status, created_at
                    FROM "Transactions"
                    ON CONFLICT (transaction_id) DO NOTHING
                    '''
                )
                _sync_sequence(cursor, 'transactions', 'transaction_id')

            if legacy_tickets_exists and _table_count(cursor, 'support_tickets') == 0:
                cursor.execute(
                    '''
                    INSERT INTO support_tickets (
                        ticket_id, user_id, ticket_type, status, description,
                        logs_id, created_at, updated_at, resolved_at
                    )
                    SELECT
                        ticket_id, user_id, ticket_type, status, description,
                        CAST(logs_id AS TEXT), created_at, updated_at, resolved_at
                    FROM "Support_tickets"
                    ON CONFLICT (ticket_id) DO NOTHING
                    '''
                )
                _sync_sequence(cursor, 'support_tickets', 'ticket_id')

            if legacy_notifications_exists and _table_count(cursor, 'notifications') == 0:
                cursor.execute(
                    '''
                    INSERT INTO notifications (
                        notification_id, user_id, type, subject, message,
                        channel, status, created_at, sent_at
                    )
                    SELECT
                        notification_id, user_id, type, subject, message,
                        channel, status, created_at, sent_at
                    FROM "Notifications"
                    ON CONFLICT (notification_id) DO NOTHING
                    '''
                )
                _sync_sequence(cursor, 'notifications', 'notification_id')

            if legacy_logs_exists and _table_count(cursor, 'chatbot_logs') == 0:
                cursor.execute(
                    '''
                    INSERT INTO chatbot_logs (logs_id, user_id, user_input, bot_response, created_at)
                    SELECT
                        CONCAT('LEGACY-', logs_id), user_id, user_input, bot_response, created_at
                    FROM "Chatbot_logs"
                    ON CONFLICT (logs_id) DO NOTHING
                    '''
                )


def bootstrap_db() -> None:
    init_db()
    migrate_legacy_tables()
    seed_defaults()


def seed_defaults() -> None:
    now = datetime.utcnow().isoformat()
    with get_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("DELETE FROM users WHERE username = %s", ('demo',))

        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute('SELECT COUNT(*) AS count FROM users WHERE username = %s', ('admin',))
            admin_exists = cursor.fetchone()['count'] > 0
        if not admin_exists:
            with connection.cursor() as cursor:
                cursor.execute(
                    '''
                    INSERT INTO users (
                        username, password_hash, first_name, last_name, email, phone,
                        account_number, balance, pin_hash, role, is_active, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ''',
                    (
                        'admin',
                        hash_secret('admin123'),
                        'Admin',
                        'User',
                        'admin@example.com',
                        '9811111111',
                        generate_account_number(),
                        0,
                        None,
                        'admin',
                        True,
                        now,
                        now,
                    ),
                )

        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute('SELECT COUNT(*) AS count FROM bank_policies')
            existing_policies = cursor.fetchone()['count']
        policy_csv = ML_DIR / 'policy.csv'
        if existing_policies == 0 and Path(policy_csv).exists():
            with open(policy_csv, 'r', encoding='utf-8', errors='ignore', newline='') as file_obj:
                reader = csv.DictReader(file_obj)
                for row in reader:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            '''
                            INSERT INTO bank_policies (sn, policy_type, policy_topic, policy_description)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (sn) DO NOTHING
                            ''',
                            (
                                int(row['sn']),
                                row['policy_type'],
                                row['policy_topic'],
                                row['policy_description'],
                            ),
                        )
