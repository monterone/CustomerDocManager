"""Export a document produced by existing Oracle procedures."""

import oracledb
import streamlit as st

from document_manager.database.oracle_repository import (
    export_document,
    get_report_codes,
    test_oracle_connection,
)


RESULT_KEY = "oracle_export_result"


def clear_result():
    st.session_state.pop(RESULT_KEY, None)


st.title("Oracle document export")
st.caption("Generate an RTF with existing Oracle procedures, without PostgreSQL.")

if st.button("Test Oracle connection"):
    clear_result()
    try:
        username, database = test_oracle_connection()
        st.success(f"Connected to {database} as {username}.")
    except (ValueError, oracledb.Error) as error:
        st.error(str(error))

try:
    reports = get_report_codes()
except ValueError as error:
    clear_result()
    st.info(str(error))
    st.stop()

report_code = st.selectbox(
    "Report code", reports, key="oracle_report_code", on_change=clear_result
)
account = st.text_input(
    "Account number", key="oracle_account", on_change=clear_result
).strip()
selection = (account, report_code)

if st.button("Generate document", type="primary", disabled=not account):
    clear_result()
    try:
        with st.spinner("Generating document in Oracle..."):
            data = export_document(account, report_code)
        st.session_state[RESULT_KEY] = {"selection": selection, "data": data}
    except (ValueError, oracledb.Error) as error:
        st.error(str(error))

result = st.session_state.get(RESULT_KEY)
if result and result["selection"] == selection:
    st.success("RTF document generated.")
    st.download_button(
        "Download RTF",
        data=result["data"],
        file_name=f"{report_code}.rtf",
        mime="application/rtf",
        on_click="ignore",
    )
