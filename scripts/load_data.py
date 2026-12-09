from __future__ import annotations

import argparse
import csv
import io
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path

from app.db import DB_PATH, connect, normalize, search_cum

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
DDINTER_DIR = PROJECT_ROOT / "data" / "ddinter"

USER_AGENT = "MediClaro-hackathon-loader/0.1"

CUM_FULL_URL = (
    "https://www.datos.gov.co/api/views/i7cb-raxc/rows.csv?accessType=DOWNLOAD"
)
CUM_PAGE_URL_TEMPLATE = (
    "https://www.datos.gov.co/resource/i7cb-raxc.csv"
    "?$limit={limit}&$offset={offset}&$order=:id"
)
OTC_URL = "https://www.datos.gov.co/resource/xzwx-qpja.csv?$limit=5000"

DDINTER_LETTERS = (
    "A",
    "B",
    "C",
    "D",
    "G",
    "H",
    "J",
    "L",
    "M",
    "N",
    "P",
    "R",
    "S",
    "V",
)
DDINTER_URL_TEMPLATE = (
    "https://ddinter2.scbdd.com/static/media/download/"
    "ddinter_downloads_code_{letter}.csv"
)

EXPECTED_CUM_COLUMNS = (
    "expediente",
    "producto",
    "titular",
    "registrosanitario",
    "fechaexpedicion",
    "fechavencimiento",
    "estadoregistro",
    "expedientecum",
    "consecutivocum",
    "cantidadcum",
    "descripcioncomercial",
    "estadocum",
    "fechaactivo",
    "fechainactivo",
    "muestramedica",
    "unidad",
    "atc",
    "descripcionatc",
    "viaadministracion",
    "concentracion",
    "principioactivo",
    "unidadmedida",
    "cantidad",
    "unidadreferencia",
    "formafarmaceutica",
    "nombrerol",
    "tiporol",
    "modalidad",
    "ium",
)

COMPUTED_CUM_COLUMNS = ("principio_norm", "producto_norm", "registro_norm")

SECTION_6_PAIRS = (
    ("Warfarin", "Ibuprofen"),
    ("Enalapril", "Spironolactone"),
    ("Sertraline", "Tramadol"),
    ("Simvastatin", "Clarithromycin"),
    ("Metformin", "Losartan"),
)

_BATCH_SIZE = 5000


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _normalize_registro(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", "", value.upper())


def _make_request(url: str) -> urllib.request.Request:
    return urllib.request.Request(url, headers={"User-Agent": USER_AGENT})


def _stream_download(url: str, dest: Path, timeout: int = 300) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_name(dest.name + ".part")
    req = _make_request(url)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            with tmp_path.open("wb") as out:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
        tmp_path.replace(dest)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return dest


def download_cum_csv(
    dest: Path = RAW_DIR / "cum.csv",
    timeout: int = 300,
    page_size: int = 50_000,
) -> Path:
    """Download the full INVIMA CUM CSV, falling back to Socrata pagination."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        print(f"Downloading CUM full CSV to {dest}...")
        return _stream_download(CUM_FULL_URL, dest, timeout=timeout)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(
            f"WARNING: Full CUM download failed ({exc}); "
            f"falling back to paginated Socrata API.",
            file=sys.stderr,
        )

    tmp_path = dest.with_name(dest.name + ".part")
    offset = 0
    header: list[str] | None = None
    try:
        with tmp_path.open("w", encoding="utf-8", newline="") as out:
            writer = csv.writer(out)
            while True:
                url = CUM_PAGE_URL_TEMPLATE.format(
                    limit=page_size, offset=offset
                )
                req = _make_request(url)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    text_stream = io.TextIOWrapper(
                        resp, encoding="utf-8-sig", newline=""
                    )
                    reader = csv.reader(text_stream)
                    page_header = next(reader, None)
                    if not page_header:
                        break
                    if header is None:
                        header = [col.strip().lower() for col in page_header]
                        writer.writerow(header)
                    page_count = 0
                    for row in reader:
                        if not row:
                            continue
                        writer.writerow(row)
                        page_count += 1
                if page_count == 0:
                    break
                offset += page_size
        tmp_path.replace(dest)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return dest


def _iter_csv_dicts(path: Path) -> Iterator[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return
        field_map = [
            (orig, orig.strip().lower())
            for orig in reader.fieldnames
            if orig is not None
        ]
        for raw_row in reader:
            yield {
                lower: (raw_row.get(orig) or "")
                for orig, lower in field_map
                if lower
            }


def load_cum_rows(
    conn: sqlite3.Connection,
    rows: Iterable[Mapping[str, str | None]],
    columns: Sequence[str] | None = None,
) -> int:
    """Drop and recreate the `cum` table, inserting rows and computed columns."""
    row_iter = iter(rows)
    first_row: dict[str, str] | None = None

    if columns is not None:
        raw_cols_iter = (col.strip().lower() for col in columns if col.strip())
    else:
        raw_first = next(row_iter, None)
        if raw_first is not None:
            first_row = {
                k.strip().lower(): ("" if v is None else str(v))
                for k, v in raw_first.items()
                if k and k.strip()
            }
            raw_cols_iter = iter(first_row.keys())
        else:
            raw_cols_iter = iter(EXPECTED_CUM_COLUMNS)

    seen: set[str] = set()
    raw_cols: list[str] = []
    for col in raw_cols_iter:
        if col in COMPUTED_CUM_COLUMNS or col in seen:
            continue
        seen.add(col)
        raw_cols.append(col)

    all_cols = [*raw_cols, *COMPUTED_CUM_COLUMNS]
    col_defs = ", ".join(f"{_quote_ident(col)} TEXT" for col in all_cols)
    col_names_sql = ", ".join(_quote_ident(col) for col in all_cols)
    placeholders = ", ".join("?" for _ in all_cols)
    insert_sql = f"INSERT INTO cum ({col_names_sql}) VALUES ({placeholders})"

    def _to_tuple(row: Mapping[str, str | None]) -> tuple[str, ...]:
        lowered = {
            k.strip().lower(): ("" if v is None else str(v))
            for k, v in row.items()
            if k and k.strip()
        }
        values = [lowered.get(col, "") for col in raw_cols]
        values.append(normalize(lowered.get("principioactivo", "")))
        values.append(normalize(lowered.get("producto", "")))
        values.append(_normalize_registro(lowered.get("registrosanitario", "")))
        return tuple(values)

    total = 0
    with conn:
        conn.execute("DROP TABLE IF EXISTS cum")
        conn.execute(f"CREATE TABLE cum ({col_defs})")

        batch: list[tuple[str, ...]] = []
        if first_row is not None:
            batch.append(_to_tuple(first_row))

        for row in row_iter:
            batch.append(_to_tuple(row))
            if len(batch) >= _BATCH_SIZE:
                conn.executemany(insert_sql, batch)
                total += len(batch)
                batch.clear()

        if batch:
            conn.executemany(insert_sql, batch)
            total += len(batch)

        conn.execute(
            'CREATE INDEX idx_cum_registro_norm ON cum("registro_norm")'
        )
        conn.execute(
            'CREATE INDEX idx_cum_principio_norm ON cum("principio_norm")'
        )
        # match._combo_presentations groups by presentation
        conn.execute(
            'CREATE INDEX idx_cum_presentation ON cum("expediente", "consecutivocum")'
        )
        if "atc" in all_cols:
            conn.execute('CREATE INDEX idx_cum_atc ON cum("atc")')

    return total


def load_otc_rows(
    conn: sqlite3.Connection,
    rows: Iterable[Mapping[str, str | None]],
) -> int:
    """Drop and recreate the `otc` table from an iterable of dict rows."""
    insert_sql = (
        "INSERT INTO otc (principioactivo, formafarmaceutica, principio_norm) "
        "VALUES (?, ?, ?)"
    )
    total = 0
    with conn:
        conn.execute("DROP TABLE IF EXISTS otc")
        conn.execute(
            """
            CREATE TABLE otc (
                principioactivo TEXT,
                formafarmaceutica TEXT,
                principio_norm TEXT
            )
            """
        )
        batch: list[tuple[str, str, str]] = []
        for row in rows:
            lowered = {
                k.strip().lower(): ("" if v is None else str(v))
                for k, v in row.items()
                if k and k.strip()
            }
            principio = lowered.get("principioactivo", "")
            forma = lowered.get("formafarmaceutica", "")
            batch.append((principio, forma, normalize(principio)))
            if len(batch) >= _BATCH_SIZE:
                conn.executemany(insert_sql, batch)
                total += len(batch)
                batch.clear()
        if batch:
            conn.executemany(insert_sql, batch)
            total += len(batch)
    return total


def download_ddinter_files(
    dest_dir: Path = DDINTER_DIR,
    timeout: int = 120,
) -> list[Path]:
    """Download DDInter 2.0 CSV files, skipping already-present non-empty files."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for letter in DDINTER_LETTERS:
        dest = dest_dir / f"ddinter_downloads_code_{letter}.csv"
        if dest.exists() and dest.stat().st_size > 0:
            paths.append(dest)
            continue
        url = DDINTER_URL_TEMPLATE.format(letter=letter)
        try:
            print(f"Downloading DDInter letter {letter} to {dest}...")
            _stream_download(url, dest, timeout=timeout)
            if dest.exists() and dest.stat().st_size > 0:
                paths.append(dest)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(
                f"WARNING: Failed to download DDInter file for letter "
                f"{letter} ({url}): {exc}",
                file=sys.stderr,
            )
    return paths


def load_ddinter_rows(
    conn: sqlite3.Connection,
    rows: Iterable[Mapping[str, str | None]],
) -> tuple[int, int]:
    """Drop and recreate `ddinter` and `ddinter_drug`, deduplicating unordered pairs."""
    insert_pair_sql = (
        "INSERT OR IGNORE INTO ddinter "
        "(id_a, drug_a, id_b, drug_b, level, drug_a_norm, drug_b_norm) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)"
    )
    insert_drug_sql = (
        "INSERT OR IGNORE INTO ddinter_drug (ddinter_id, name, name_norm) "
        "VALUES (?, ?, ?)"
    )

    with conn:
        conn.execute("DROP TABLE IF EXISTS ddinter")
        conn.execute("DROP TABLE IF EXISTS ddinter_drug")
        conn.execute(
            """
            CREATE TABLE ddinter (
                id_a TEXT NOT NULL,
                drug_a TEXT NOT NULL,
                id_b TEXT NOT NULL,
                drug_b TEXT NOT NULL,
                level TEXT NOT NULL,
                drug_a_norm TEXT NOT NULL,
                drug_b_norm TEXT NOT NULL,
                UNIQUE(id_a, id_b)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE ddinter_drug (
                ddinter_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                name_norm TEXT NOT NULL
            )
            """
        )

        pair_batch: list[tuple[str, str, str, str, str, str, str]] = []
        drug_batch: list[tuple[str, str, str]] = []

        for row in rows:
            lowered = {
                k.strip().lower(): ("" if v is None else str(v).strip())
                for k, v in row.items()
                if k and k.strip()
            }
            id_a = lowered.get("ddinterid_a", "")
            drug_a = lowered.get("drug_a", "")
            id_b = lowered.get("ddinterid_b", "")
            drug_b = lowered.get("drug_b", "")
            level = lowered.get("level", "")
            if not id_a or not id_b:
                continue

            if id_a > id_b:
                id_a, id_b = id_b, id_a
                drug_a, drug_b = drug_b, drug_a

            drug_a_norm = normalize(drug_a)
            drug_b_norm = normalize(drug_b)

            pair_batch.append(
                (id_a, drug_a, id_b, drug_b, level, drug_a_norm, drug_b_norm)
            )
            drug_batch.append((id_a, drug_a, drug_a_norm))
            drug_batch.append((id_b, drug_b, drug_b_norm))

            if len(pair_batch) >= _BATCH_SIZE:
                conn.executemany(insert_pair_sql, pair_batch)
                conn.executemany(insert_drug_sql, drug_batch)
                pair_batch.clear()
                drug_batch.clear()

        if pair_batch:
            conn.executemany(insert_pair_sql, pair_batch)
            conn.executemany(insert_drug_sql, drug_batch)

        conn.execute(
            "CREATE INDEX idx_ddinter_drug_a_norm ON ddinter(drug_a_norm)"
        )
        conn.execute(
            "CREATE INDEX idx_ddinter_drug_b_norm ON ddinter(drug_b_norm)"
        )
        conn.execute(
            "CREATE INDEX idx_ddinter_drug_name_norm ON ddinter_drug(name_norm)"
        )

    pair_count = int(conn.execute("SELECT COUNT(*) FROM ddinter").fetchone()[0])
    drug_count = int(
        conn.execute("SELECT COUNT(*) FROM ddinter_drug").fetchone()[0]
    )
    return pair_count, drug_count


def _iter_ddinter_files(paths: Sequence[Path]) -> Iterator[dict[str, str]]:
    for path in paths:
        yield from _iter_csv_dicts(path)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def print_report(conn: sqlite3.Connection) -> int:
    """Print summary statistics and verification checks; return `cum` row count."""
    print("\n=== MediClaro DB Summary ===")
    cum_count = 0

    for table in ("cum", "otc", "ddinter", "ddinter_drug"):
        if not _table_exists(conn, table):
            print(f"Table {table}: not present (0 rows)")
            continue
        count = int(
            conn.execute(
                f"SELECT COUNT(*) FROM {_quote_ident(table)}"
            ).fetchone()[0]
        )
        cols = [
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({_quote_ident(table)})")
        ]
        print(f"Table {table}: {count} rows | columns ({len(cols)}): {', '.join(cols)}")
        if table == "cum":
            cum_count = count

    if _table_exists(conn, "cum"):
        activo_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM cum WHERE estadocum = 'Activo'"
            ).fetchone()[0]
        )
        print(f"\nCUM estadocum = 'Activo': {activo_count}")

    if _table_exists(conn, "ddinter"):
        print("\nDDInter level counts:")
        for row in conn.execute(
            "SELECT level, COUNT(*) AS cnt FROM ddinter "
            "GROUP BY level ORDER BY cnt DESC"
        ):
            print(f"  {row['level']}: {row['cnt']}")

    if _table_exists(conn, "cum"):
        print('\nLosartan check (first 5 rows of search_cum(conn, "losartan")):')
        losartan_rows = search_cum(conn, "losartan", limit=5)
        if not losartan_rows:
            print("  (no rows)")
        for row in losartan_rows:
            keys = set(row.keys())
            fields = (
                row["producto"] if "producto" in keys else "",
                row["principioactivo"] if "principioactivo" in keys else "",
                row["cantidad"] if "cantidad" in keys else "",
                row["unidadmedida"] if "unidadmedida" in keys else "",
                row["registrosanitario"] if "registrosanitario" in keys else "",
                row["estadocum"] if "estadocum" in keys else "",
            )
            print("  " + " | ".join(fields))

    print("\nSection-6 DDInter interaction checks:")
    if not _table_exists(conn, "ddinter"):
        for drug_a, drug_b in SECTION_6_PAIRS:
            print(f"  {drug_a} + {drug_b}: no row")
    else:
        for drug_a, drug_b in SECTION_6_PAIRS:
            a_norm = normalize(drug_a)
            b_norm = normalize(drug_b)
            matches = conn.execute(
                """
                SELECT DISTINCT level
                FROM ddinter
                WHERE (drug_a_norm = ? AND drug_b_norm = ?)
                   OR (drug_a_norm = ? AND drug_b_norm = ?)
                """,
                (a_norm, b_norm, b_norm, a_norm),
            ).fetchall()
            if matches:
                levels = ", ".join(row["level"] for row in matches)
                print(f"  {drug_a} + {drug_b}: {levels}")
            else:
                print(f"  {drug_a} + {drug_b}: no row")

    return cum_count


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Load INVIMA CUM, OTC, and DDInter data into MediClaro SQLite DB."
    )
    parser.add_argument(
        "--skip-cum",
        action="store_true",
        help="Skip downloading and loading INVIMA CUM.",
    )
    parser.add_argument(
        "--skip-ddinter",
        action="store_true",
        help="Skip downloading and loading DDInter 2.0.",
    )
    parser.add_argument(
        "--skip-otc",
        action="store_true",
        help="Skip downloading and loading the INVIMA OTC list.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    conn = connect(DB_PATH)
    try:
        if not args.skip_cum:
            cum_csv = download_cum_csv()
            load_cum_rows(conn, _iter_csv_dicts(cum_csv))

        if not args.skip_otc:
            otc_csv = RAW_DIR / "otc.csv"
            print(f"Downloading OTC CSV to {otc_csv}...")
            _stream_download(OTC_URL, otc_csv, timeout=120)
            load_otc_rows(conn, _iter_csv_dicts(otc_csv))

        if not args.skip_ddinter:
            ddinter_files = download_ddinter_files()
            load_ddinter_rows(conn, _iter_ddinter_files(ddinter_files))

        cum_count = print_report(conn)
    finally:
        conn.close()

    return 0 if cum_count > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
