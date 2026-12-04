"""Call existing Oracle procedures and retrieve the resulting RTF CLOB."""

import codecs
import os
import re

import oracledb
from dotenv import load_dotenv

from document_manager.database.oracle_connection import get_oracle_connection
from document_manager.paths import PROJECT_ROOT


def test_oracle_connection():
    with get_oracle_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT USER, SYS_CONTEXT('USERENV', 'DB_NAME') FROM dual"
            )
            return cursor.fetchone()


def get_report_codes():
    load_dotenv(PROJECT_ROOT / ".env")
    codes = list(dict.fromkeys(
        code.strip() for code in os.getenv("ORACLE_REPORT_CODES", "").split(",")
        if code.strip()
    ))
    if not codes:
        raise ValueError("Configure ORACLE_REPORT_CODES in your local .env.")
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", code) for code in codes):
        raise ValueError("Report codes must contain only letters, digits, _ or -.")
    return codes


def _procedure_name(setting):
    value = os.getenv(setting, "").strip()
    identifier = r"[A-Za-z][A-Za-z0-9_$#]*"
    if not re.fullmatch(rf"{identifier}(?:\.{identifier}){{1,2}}", value):
        raise ValueError(f"Configure {setting} as PACKAGE.PROCEDURE or SCHEMA.PACKAGE.PROCEDURE.")
    return value


def export_document(account, report_code):
    """Return RTF bytes from two configured procedures in one Oracle session.

    Expected signatures: generator(account, report_code);
    reader(target IN OUT CLOB, slot PLS_INTEGER).
    """
    if not isinstance(account, str) or not account.strip():
        raise ValueError("Enter an account number.")
    if report_code not in get_report_codes():
        raise ValueError("The selected report is not configured for export.")

    generator = _procedure_name("ORACLE_EXPORT_PROCEDURE")
    reader = _procedure_name("ORACLE_CLOB_PROCEDURE")
    try:
        slot = int(os.getenv("ORACLE_LOB_INDEX", "2"))
    except ValueError as error:
        raise ValueError("ORACLE_LOB_INDEX must be a positive integer.") from error
    if not 1 <= slot <= 2147483647:
        raise ValueError("ORACLE_LOB_INDEX must be a positive PLS_INTEGER.")

    encoding = os.getenv("ORACLE_RTF_ENCODING", "ascii").strip()
    try:
        codecs.lookup(encoding)
    except LookupError as error:
        raise ValueError("Unknown ORACLE_RTF_ENCODING.") from error

    with get_oracle_connection() as connection:
        with connection.cursor() as cursor:
            # The reader trims and appends to an existing CLOB, not a NULL locator.
            target = connection.createlob(oracledb.DB_TYPE_CLOB)
            result = cursor.var(oracledb.DB_TYPE_CLOB)
            result.setvalue(0, target)

            cursor.callproc(generator, [account.strip(), report_code])
            cursor.callproc(reader, [result, slot])

            lob = result.getvalue()
            content = lob.read() if hasattr(lob, "read") else lob

    if not isinstance(content, str) or not content.lstrip().startswith(r"{\rtf"):
        raise ValueError("Oracle did not return a nonempty RTF document.")
    try:
        # Never silently replace characters or rewrite the returned RTF.
        return content.encode(encoding, errors="strict")
    except (UnicodeError, LookupError) as error:
        raise ValueError(
            "RTF contains characters not representable in ORACLE_RTF_ENCODING. "
            "Confirm the source RTF code page before changing this setting."
        ) from error
