"""Call existing Oracle procedures and retrieve the resulting RTF CLOB."""

import codecs
import json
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


def _validate_procedure(value, setting):
    identifier = r"[A-Za-z][A-Za-z0-9_$#]*"
    if not isinstance(value, str) or not re.fullmatch(
        rf"{identifier}(?:\.{identifier}){{1,2}}", value.strip()
    ):
        raise ValueError(f"Configure {setting} as PACKAGE.PROCEDURE or SCHEMA.PACKAGE.PROCEDURE.")
    return value.strip()


def _procedure_name(setting):
    return _validate_procedure(os.getenv(setting, ""), setting)


def get_reports():
    """Read the local allowlist; fall back to the original environment configuration."""
    load_dotenv(PROJECT_ROOT / ".env")
    path = PROJECT_ROOT / "oracle_reports.json"

    try:
        with path.open(encoding="utf-8") as file:
            reports = json.load(file)
    except FileNotFoundError:
        codes = list(dict.fromkeys(
            code.strip() for code in os.getenv("ORACLE_REPORT_CODES", "").split(",")
            if code.strip()
        ))
        if not codes:
            raise ValueError("Create local oracle_reports.json from the example, or configure ORACLE_REPORT_CODES.")
        procedure = _procedure_name("ORACLE_EXPORT_PROCEDURE")
        reports = {
            code: {"name": code, "procedure": procedure, "input_label": "Account number"}
            for code in codes
        }
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("Could not read oracle_reports.json.") from error

    if not isinstance(reports, dict) or not reports:
        raise ValueError("Configure at least one report in oracle_reports.json.")

    validated = {}
    for code, report in reports.items():
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_#-]+", code):
            raise ValueError("Report codes must contain only letters, digits, _, # or -.")
        if not isinstance(report, dict):
            raise ValueError(f"Report {code} must be an object.")
        for field in ("name", "input_label"):
            if not isinstance(report.get(field), str) or not report[field].strip():
                raise ValueError(f"Report {code} requires {field}.")
        input_type = report.get("input_type", "text")
        if input_type not in ("text", "integer"):
            raise ValueError(f"Report {code}: input_type must be text or integer.")
        validated[code] = {
            "name": report["name"].strip(),
            "procedure": _validate_procedure(report.get("procedure"), f"report {code} procedure"),
            "input_label": report["input_label"].strip(),
            "input_type": input_type,
        }
    return validated


def get_report_codes():
    return list(get_reports())


def _input_parameter(input_value, report):
    if not isinstance(input_value, str) or not input_value.strip():
        raise ValueError(f"Enter {report['input_label']}.")
    value = input_value.strip()
    if report["input_type"] == "integer":
        if not re.fullmatch(r"[+-]?[0-9]+", value):
            raise ValueError(f"{report['input_label']} must be an integer.")
        return int(value)
    return value


def export_document(input_value, report_code):
    """Return RTF bytes using an approved generator(value, report_code)."""
    reports = get_reports()
    if report_code not in reports:
        raise ValueError("The selected report is not configured for export.")

    report = reports[report_code]
    generator = report["procedure"]
    parameter = _input_parameter(input_value, report)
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

            cursor.callproc(generator, [parameter, report_code])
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
