import streamlit as st
import pandas as pd
from streamlit_gsheets import GSheetsConnection
import streamlit_authenticator as stauth

# -----------------------------
# Page Config
# -----------------------------
st.set_page_config(page_title="Barcode Assignment System", layout="wide")

# -----------------------------
# Authentication
# -----------------------------
credentials = {
    "usernames": {
        user: dict(info)
        for user, info in st.secrets["auth"]["usernames"].items()
    }
}

authenticator = stauth.Authenticate(
    credentials,
    st.secrets["auth"]["cookie_name"],
    st.secrets["auth"]["cookie_key"],
    st.secrets["auth"]["cookie_expiry_days"]
)

authenticator.login()

authentication_status = st.session_state.get("authentication_status")
name = st.session_state.get("name")
username = st.session_state.get("username")

if authentication_status is False:
    st.error("❌ Username or password incorrect")

elif authentication_status is None:
    st.warning("Please enter your username and password")

elif authentication_status:

    # -----------------------------
    # Title
    # -----------------------------
    st.sidebar.success(f"Logged in as {name}")
    st.title("Barcode Assignment System ")

    # -----------------------------
    # Google Sheets Connection
    # -----------------------------
    conn = st.connection("gsheets", type=GSheetsConnection)

    @st.cache_data(ttl=20)
    def load_data():
        df = conn.read(worksheet="HTB_Sheet", usecols=list(range(23)), ttl=5)
        df.reset_index(drop=True, inplace=True)

        # Ensure QR_Code column exists
        if "QR_Code" not in df.columns:
            df["QR_Code"] = ""

        if "Storage" not in df.columns:
            df["Storage"] = ""

        # Normalize empty values
        df["QR_Code"] = df["QR_Code"].fillna("")
        df["Storage"] = df["Storage"].fillna("").astype(str)

        return df

    df = load_data()

    # -----------------------------
    # Clean Data Types
    # -----------------------------

    numeric_columns = [
        "Collecting Event No",
        "Year"
    ]

    for col in numeric_columns:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")

    # -----------------------------
    # Session State
    # -----------------------------
    if "qr_input" not in st.session_state:
        st.session_state.qr_input = ""

    if "qr_message" not in st.session_state:
        st.session_state.qr_message = None

    if "selected_record_index" not in st.session_state:
        st.session_state.selected_record_index = None

    if "storage_input" not in st.session_state:
        st.session_state.storage_input = ""

    # -----------------------------
    # Filtering Section
    # -----------------------------
    st.sidebar.header("Filter Specimens")

    # Year filter
    year = st.sidebar.selectbox(
        "Year",
        sorted(df["Year"].dropna().unique())
    )

    # Event filter
    event = st.sidebar.selectbox(
        "Collecting Event",
        sorted(df["Collecting Event No"].dropna().unique())
    )

    # ------------------------------------------------
    # First restrict dataset based on Year + Event
    # ------------------------------------------------
    df_event = df[
        (df["Year"] == year) &
        (df["Collecting Event No"] == event)
    ]

    # Choose filtering method
    filter_type = st.sidebar.radio(
        "Filter Specimens By",
        ["Family", "Taxon"]
    )

    # Conditional filter
    if filter_type == "Family":

        family = st.sidebar.selectbox(
            "Family",
            sorted(df_event["family"].dropna().unique())
        )

        filtered = df_event[df_event["family"] == family]

    else:

        taxon = st.sidebar.selectbox(
            "Taxon",
            sorted(df_event["taxon"].dropna().unique())
        )

        filtered = df_event[df_event["taxon"] == taxon]


    # Optional toggle
    unassigned_only = st.sidebar.checkbox(
        "Unassigned Only",
        value=True
    )

    if unassigned_only:
        filtered = filtered[filtered["QR_Code"] == ""]

    authenticator.logout("Logout", "sidebar")

    st.subheader(f"🔎 {len(filtered)} candidate records found")

    if len(filtered) == 0:
        st.warning("No matching records.")
        st.stop()

    # -----------------------------
    # Display Columns
    # -----------------------------
    display_columns = [
        "taxon",
        "lifeStage",
        "count",
        "Site Code",
        "Transect"
    ]

    st.markdown("### 📋 Available Records")

    display_df = filtered[display_columns].copy()
    display_df.insert(0, "Select", False)

    # Preserve selection
    if st.session_state.selected_record_index in display_df.index:
        display_df.loc[st.session_state.selected_record_index, "Select"] = True

    edited_df = st.data_editor(
        display_df,
        use_container_width=True,
        hide_index=True,
        disabled=[col for col in display_df.columns if col != "Select"],
        column_config={
            "Select": st.column_config.CheckboxColumn(
                "Select",
                help="Select ONE record to assign QR"
            )
        },
        key="record_table"
    )

    selected_rows = edited_df[edited_df["Select"]]

    # Enforce single selection
    if len(selected_rows) > 1:
        st.warning("⚠️ Only one record can be selected.")
        st.session_state.selected_record_index = selected_rows.index[0]
    elif len(selected_rows) == 1:
        st.session_state.selected_record_index = selected_rows.index[0]
    else:
        st.session_state.selected_record_index = None

    # -----------------------------
    # QR Assignment Logic
    # -----------------------------
    def process_qr():
        qr_value = st.session_state.qr_input.strip()
        storage_value = st.session_state.storage_input.strip()
        record_index = st.session_state.selected_record_index

        if not qr_value:
            return

        if record_index is None:
            st.session_state.qr_message = ("error", "❌ No record selected.")
            st.session_state.qr_input = ""
            return

        # 🔥 Reload fresh copy (multi-user safe)
        fresh_df = conn.read(worksheet="HTB_Sheet")
        fresh_df.reset_index(drop=True, inplace=True)
        fresh_df["QR_Code"] = fresh_df["QR_Code"].fillna("")
        fresh_df["Storage"] = fresh_df["Storage"].fillna("").astype(str)

        # Duplicate check
        if qr_value in fresh_df["QR_Code"].values:
            st.session_state.qr_message = ("error", "⚠️ This QR code is already assigned!")
            st.session_state.qr_input = ""
            return

        # Assign QR
        fresh_df.at[record_index, "QR_Code"] = qr_value
        fresh_df.at[record_index, "Storage"] = storage_value

        # Write entire dataframe back
        conn.update(
            worksheet="HTB_Sheet",
            data=fresh_df
        )

        st.session_state.qr_message = ("success", "✅ QR Code successfully assigned!")

        # Clear selection + input
        st.session_state.selected_record_index = None
        st.session_state.clear_qr = True

        # Clear cache + refresh
        st.cache_data.clear()
        st.rerun()

    # -----------------------------
    # QR Input Section
    # -----------------------------
    # Clear inputs safely on rerun
    if st.session_state.get("clear_qr", False):
        st.session_state.qr_input = ""
        st.session_state.storage_input = ""
        st.session_state.clear_qr = False

    st.markdown("---")
    st.markdown("### 📷 Scan QR Code")

    st.text_input(
        "Scan QR Code Here",
        key="qr_input",
        #on_change=process_qr
    )

    st.markdown("---")
    st.markdown("### Add Storage")

    storage_input = st.text_input(
        "Storage Location",
        key="storage_input",
        placeholder="e.g. Jar 1"
    )

    if st.button("Assign QR + Storage"):
        process_qr()

    message_placeholder = st.empty()

    if st.session_state.qr_message:
        msg_type, msg_text = st.session_state.qr_message

        if msg_type == "success":
            message_placeholder.success(msg_text)
        elif msg_type == "error":
            message_placeholder.error(msg_text)
            