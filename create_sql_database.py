import re
import sqlite3
import pandas as pd


CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS "Awards" (
  "AwardNumber" INTEGER PRIMARY KEY,
  "Title" TEXT,
  "NSFOrganization" TEXT,
  "Program(s)" TEXT,
  "StartDate" TEXT,              -- ISO 'YYYY-MM-DD'
  "LastAmendmentDate" TEXT,      -- ISO 'YYYY-MM-DD'
  "PrincipalInvestigator" TEXT,
  "State" TEXT,
  "Organization" TEXT,
  "AwardInstrument" TEXT,
  "ProgramManager" TEXT,
  "EndDate" TEXT,                -- ISO 'YYYY-MM-DD'
  "AwardedAmountToDate" REAL,
  "Co-PIName(s)" TEXT,
  "PIEmailAddress" TEXT,
  "OrganizationStreet" TEXT,
  "OrganizationCity" TEXT,
  "OrganizationState" TEXT,
  "OrganizationZip" TEXT,        -- keep as TEXT (leading zeros / variable length)
  "OrganizationPhone" TEXT,      -- keep as TEXT (formatting / leading zeros)
  "NSFDirectorate" TEXT,
  "ProgramElementCode(s)" TEXT,
  "ProgramReferenceCode(s)" TEXT,
  "ARRAAmount" REAL,
  "Abstract" TEXT
);
"""


def _clean_currency_to_float(x):
    """
    Convert strings like '$101,598.00' or '$0.00 ' to float.
    Returns None for blanks.
    """
    if x is None:
        return None
    s = str(x).strip()
    if s == "" or s.lower() == "nan":
        return None
    s = s.replace("$", "").replace(",", "").strip()
    # Some CSVs may have trailing spaces; after strip should be fine.
    try:
        return float(s)
    except Exception:
        # If it contains non-numeric junk, return None rather than fail.
        return None


def _parse_date_to_iso(x):
    """
    Convert dates like '9/1/25' or '8/15/25' to ISO 'YYYY-MM-DD'.
    Returns None for blanks.
    """
    if x is None:
        return None
    s = str(x).strip()
    if s == "" or s.lower() == "nan":
        return None
    dt = pd.to_datetime(s, errors="coerce", infer_datetime_format=True)
    if pd.isna(dt):
        return None
    return dt.strftime("%Y-%m-%d")


def load_awards_csv_to_sqlite(csv_path, db_path, table_name="Awards"):
    """
    Reads the Awards CSV, cleans types (dates/currency, zip/phone as text),
    creates a SQLite DB + table, and loads rows.

    Returns: (n_rows_inserted, db_path, table_name)
    """
    # Read as strings first to avoid losing leading zeros on Zip/Phone
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)

    # Normalize blanks to None for SQLite inserts
    df = df.applymap(lambda v: v.strip() if isinstance(v, str) else v)
    df = df.replace({"": None})

    # Cast / clean key fields
    df["AwardNumber"] = df["AwardNumber"].apply(lambda v: int(v) if v is not None else None)

    # Dates -> ISO
    for c in ["StartDate", "EndDate", "LastAmendmentDate"]:
        df[c] = df[c].apply(_parse_date_to_iso)

    # Currency -> float
    for c in ["AwardedAmountToDate", "ARRAAmount"]:
        df[c] = df[c].apply(_clean_currency_to_float)

    # Ensure Zip/Phone remain text (already strings, but enforce)
    for c in ["OrganizationZip", "OrganizationPhone"]:
        df[c] = df[c].apply(lambda v: str(v) if v is not None else None)

    # Connect + create + load
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")

        # Create table
        conn.execute(CREATE_TABLE_SQL)

        # Insert (replace if AwardNumber already exists)
        cols = list(df.columns)
        col_list = ", ".join([f'"{c}"' for c in cols])
        placeholders = ", ".join(["?"] * len(cols))
        insert_sql = f'INSERT OR REPLACE INTO "{table_name}" ({col_list}) VALUES ({placeholders});'

        rows = df.itertuples(index=False, name=None)
        conn.executemany(insert_sql, rows)
        conn.commit()

        return (len(df), db_path, table_name)
    finally:
        conn.close()


if __name__ == "__main__":
    # Example usage (edit paths as needed)
    n, db, table = load_awards_csv_to_sqlite(
        csv_path="Awards.csv",
        db_path="awards.db",
        table_name="Awards",
    )
    print(f"Loaded {n} rows into {db} (table: {table}).")
