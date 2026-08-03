from app.classification import classify


def test_read_verbs():
    for verb in ("SELECT", "SHOW", "DESCRIBE", "EXPLAIN"):
        flags = classify(verb)
        assert flags == {"is_read": True, "is_write": False, "is_ddl": False, "is_privilege_change": False}


def test_write_verbs():
    for verb in ("INSERT", "UPDATE", "DELETE", "MERGE", "TRUNCATE", "CALL"):
        flags = classify(verb)
        assert flags == {"is_read": False, "is_write": True, "is_ddl": False, "is_privilege_change": False}


def test_ddl_verbs():
    for verb in ("CREATE", "ALTER", "DROP", "RENAME", "COMMENT"):
        flags = classify(verb)
        assert flags == {"is_read": False, "is_write": False, "is_ddl": True, "is_privilege_change": False}


def test_privilege_verbs():
    for verb in ("GRANT", "REVOKE"):
        flags = classify(verb)
        assert flags == {"is_read": False, "is_write": False, "is_ddl": False, "is_privilege_change": True}


def test_unknown_verb_gets_all_false_flags_and_does_not_raise():
    flags = classify("VACUUM")
    assert flags == {"is_read": False, "is_write": False, "is_ddl": False, "is_privilege_change": False}


def test_classification_is_case_insensitive():
    assert classify("select") == classify("SELECT")
