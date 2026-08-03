from app.fingerprint import normalize_sql, sql_fingerprint


def test_fingerprint_ignores_case_and_literal_values():
    a = "SELECT * FROM customers WHERE customer_id = 1234;"
    b = "select * from customers where customer_id = 9876"

    assert sql_fingerprint(a) == sql_fingerprint(b)


def test_fingerprint_ignores_repeated_whitespace():
    a = "SELECT  *   FROM customers WHERE customer_id = 1"
    b = "SELECT * FROM customers WHERE customer_id = 2"

    assert sql_fingerprint(a) == sql_fingerprint(b)


def test_fingerprint_ignores_quoted_string_literals():
    a = "UPDATE sales.orders SET order_status = 'COMPLETE' WHERE order_id = 1"
    b = "UPDATE sales.orders SET order_status = 'CANCELLED' WHERE order_id = 2"

    assert sql_fingerprint(a) == sql_fingerprint(b)


def test_fingerprint_distinguishes_different_statements():
    a = "SELECT * FROM customers WHERE customer_id = 1"
    b = "DELETE FROM customers WHERE customer_id = 1"

    assert sql_fingerprint(a) != sql_fingerprint(b)


def test_fingerprint_is_deterministic():
    sql = "SELECT customer_id, customer_name FROM public.customers WHERE customer_id = 1842"

    assert sql_fingerprint(sql) == sql_fingerprint(sql)


def test_normalize_sql_exact_algorithm():
    sql = "  SELECT  *  FROM Customers WHERE name = 'Brien' AND id = 1234;  "
    normalized = normalize_sql(sql)

    assert normalized == "select * from customers where name = ? and id = ?"


def test_normalize_sql_preserves_digits_in_identifiers():
    normalized = normalize_sql("SELECT col1 FROM table2 WHERE col1 = 5")

    assert normalized == "select col1 from table2 where col1 = ?"


def test_normalize_sql_strips_only_one_trailing_semicolon():
    assert normalize_sql("SELECT 1;") == "select ?"
    assert normalize_sql("SELECT 1") == "select ?"
