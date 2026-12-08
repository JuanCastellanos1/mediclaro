from __future__ import annotations

import sqlite3
import unicodedata
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "mediclaro.db"

_STRIP_TOKENS = frozenset(
    {
        "mg",
        "clorhidrato",
        "hidrocloruro",
        "sodico",
        "potasico",
        "maleato",
        "besilato",
        "calcico",
        "magnesico",
        "succinato",
        "tartrato",
        "fumarato",
        "sulfato",
        "mesilato",
    }
)


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with sqlite3.Row factory, creating parent dirs if needed."""
    if str(path) == ":memory:":
        conn = sqlite3.connect(":memory:")
    else:
        db_path = Path(path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def normalize(text: str | None) -> str:
    """Normalize a medicine or ingredient name per extraction-spec section 4 step 1."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(
        ch for ch in decomposed if not unicodedata.combining(ch)
    )
    cleaned = "".join(
        ch if (ch.isalnum() or ch.isspace()) else " " for ch in without_accents
    )
    tokens = [tok for tok in cleaned.split() if tok not in _STRIP_TOKENS]
    return " ".join(tokens)


def search_cum(
    conn: sqlite3.Connection, term: str, limit: int = 20
) -> list[sqlite3.Row]:
    """Search CUM rows by normalized active ingredient or product name, Activo first."""
    norm = normalize(term)
    if not norm:
        return []
    pattern = f"%{norm}%"
    cursor = conn.execute(
        """
        SELECT *
        FROM cum
        WHERE principio_norm LIKE ? OR producto_norm LIKE ?
        ORDER BY CASE WHEN estadocum = 'Activo' THEN 0 ELSE 1 END
        LIMIT ?
        """,
        (pattern, pattern, limit),
    )
    return list(cursor.fetchall())
