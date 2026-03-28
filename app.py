import streamlit as st
import json
from extractor import process_pdf

st.set_page_config(page_title="Auth PDF Parser", page_icon="🏥", layout="wide")

st.title("🏥 Medical Authorization PDF Parser")
st.caption("Upload an authorization PDF and click Run to extract structured data.")

uploaded_file = st.file_uploader("Upload Authorization PDF", type=["pdf"])

if uploaded_file:
    st.success(f"Loaded: {uploaded_file.name}")
    if st.button("▶ Run Document"):
        with st.spinner("Extracting and parsing document..."):
            result = process_pdf(uploaded_file)

        if "error" in result:
            st.error(result["error"])
        else:
            if "_warning" in result:
                st.warning(result["_warning"])
                result_clean = {k: v for k, v in result.items() if k != "_warning"}
            else:
                result_clean = result

            st.success("Document parsed successfully")

            col1, col2 = st.columns(2)

            with col1:
                st.subheader("Structured View")
                if "result" in result_clean and result_clean["result"]:
                    data = result_clean["result"][0]
                    for key, value in data.items():
                        if key == "Service/Units Approved":
                            st.markdown(f"**{key}:**")
                            for svc in value:
                                for code, units in svc.items():
                                    st.markdown(f"&nbsp;&nbsp;&nbsp;• `{code}`: {units}")
                        else:
                            st.markdown(f"**{key}:** {value}")

            with col2:
                st.subheader("Raw JSON Output")
                st.json(result_clean)

            json_str = json.dumps(result_clean, indent=2)
            st.download_button(
                label="⬇️ Download JSON",
                data=json_str,
                file_name="authorization_result.json",
                mime="application/json"
            )
