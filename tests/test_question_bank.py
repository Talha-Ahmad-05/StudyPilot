"""Tests for 6-template question bank integrity and idempotent SQLite seeding."""

from collections import Counter
from pathlib import Path
from repository.bank_loader import DEFAULT_TEMPLATE_PATH,load_question_bank_json,seed_question_bank,validate_all_templates
from repository.database import get_connection,init_database

def test_all_six_question_banks_valid_and_balanced()->None:
    """Verify all 6 templates have 200 Qs, 60/80/60 difficulties, balanced answers, and unique IDs."""
    ok,msg=validate_all_templates()
    assert ok is True,msg

    items=load_question_bank_json(DEFAULT_TEMPLATE_PATH)
    assert len(items)==200
    idx_counts=Counter(int(q["correct_index"]) for q in items)
    assert all(idx_counts[i]==50 for i in (0,1,2,3))
    diff_counts=Counter(int(q["difficulty"]) for q in items)
    assert diff_counts=={1:60,2:80,3:60}

def test_seed_question_bank_idempotent(tmp_path:Path)->None:
    """Verify question bank seeding inserts missing rows once and ignores duplicates."""
    db_file=tmp_path/"bank.db"
    init_database(db_file)

    first=seed_question_bank(db_path=db_file,json_path=DEFAULT_TEMPLATE_PATH)
    second=seed_question_bank(db_path=db_file,json_path=DEFAULT_TEMPLATE_PATH)
    assert first==200
    assert second==0
    with get_connection(db_file) as conn:
        total=int(conn.execute("SELECT COUNT(*) AS n FROM questions").fetchone()["n"])
        assert total==first
