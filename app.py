import streamlit as st
import pandas as pd
import google.generativeai as genai
import io
import zipfile
import re
import traceback
import os
import docker
import uuid
import shutil
import numpy as np

# --- 1. Helper Functions ---
st.set_page_config(page_title="Excel AI Sandbox", layout="wide")

def clean_llm_response(response_text):
    match = re.search(r'```python\s*(.*?)```', response_text, re.DOTALL)
    if match: return match.group(1).strip()
    match = re.search(r'```\s*(.*?)```', response_text, re.DOTALL)
    if match: return match.group(1).strip()
    return response_text.strip()

def run_in_docker_sandbox(dfs_dict, code_snippet):
    client = docker.from_env()
    unique_id = str(uuid.uuid4())
    sandbox_path = os.path.join(os.getcwd(), "temp_sandbox", unique_id)
    os.makedirs(sandbox_path, exist_ok=True)
    
    try:
        for name, df in dfs_dict.items():
            df.to_excel(os.path.join(sandbox_path, name), index=False)

        full_script = f"""
import pandas as pd
import os
import numpy as np
dfs = {{}}
for f in os.listdir('.'):
    if f.endswith('.xlsx') or f.endswith('.xls'):
        try: dfs[f] = pd.read_excel(f)
        except: pass

{code_snippet}

if 'transform_data' in locals():
    dfs = transform_data(dfs)

for name, df in dfs.items():
    if isinstance(df, pd.DataFrame):
        df.to_excel(name, index=False)
"""
        with open(os.path.join(sandbox_path, "transform_script.py"), "w") as f:
            f.write(full_script)

        client.containers.run(
            image="excel-safe-box",
            volumes={os.path.abspath(sandbox_path): {'bind': '/app', 'mode': 'rw'}},
            mem_limit="512m",
            network_disabled=True,
            remove=True
        )

        output_dfs = {}
        for file in os.listdir(sandbox_path):
            if file.endswith(".xlsx") and file != "transform_script.py":
                output_dfs[file] = pd.read_excel(os.path.join(sandbox_path, file))
        return output_dfs
    finally:
        shutil.rmtree(sandbox_path)

def get_transformation_code(user_instruction, file_info_dict, api_key):
    genai.configure(api_key=api_key)
    
    # --- AUTO MODEL DISCOVERY ---
    # This finds the best available model for your key to avoid 404s
    available_models = [m.name for m in genai.list_models() if 'generateContent' in m.supported_generation_methods]
    
    # Preference order
    preferred = ['models/gemini-1.5-flash', 'models/gemini-1.5-pro', 'models/gemini-pro']
    model_to_use = available_models[0] # Fallback
    for p in preferred:
        if p in available_models:
            model_to_use = p
            break
            
    model = genai.GenerativeModel(model_to_use)
    
    context_str = ""
    for name, info in file_info_dict.items():
        context_str += f"\nFile Name: '{name}'\nColumns: {info['columns']}\n"

    prompt = f"""
    You are a Senior Python Data Engineer. 
    Write a function `transform_data(dfs)` where `dfs` is a dict: {{filename: dataframe}}.
    CONTEXT: {context_str}
    USER REQUEST: "{user_instruction}"
    
    RULES:
    1. To delete rows where Department is AICTE, use:
       dfs['SIH_PS_2024.xlsx'] = dfs['SIH_PS_2024.xlsx'][dfs['SIH_PS_2024.xlsx']['Department'].astype(str).str.strip() != 'AICTE']
    2. ALWAYS update the `dfs` dictionary keys.
    3. Return modified `dfs`.
    """
    try:
        response = model.generate_content(prompt)
        return clean_llm_response(response.text)
    except Exception as e:
        return f"# Error: {e}\ndef transform_data(dfs): return dfs"

# --- 2. UI ---
st.title("🤖 Excel AI Sandbox")
api_key = st.sidebar.text_input("Google API Key", type="password")

if api_key:
    uploaded_files = st.file_uploader("Upload Excel", accept_multiple_files=True, type=['xlsx', 'xls'])
    instruction = st.text_area("Instructions", value="Delete rows where Department is AICTE")

    if st.button("🚀 Process Files"):
        if uploaded_files:
            dfs = {}
            file_info = {}
            for up_file in uploaded_files:
                df = pd.read_excel(up_file)
                dfs[up_file.name] = df
                file_info[up_file.name] = {"columns": list(df.columns)}

            with st.spinner("AI is thinking..."):
                code_snippet = get_transformation_code(instruction, file_info, api_key)
                st.code(code_snippet)

            with st.spinner("Running in Sandbox..."):
                try:
                    result_dfs = run_in_docker_sandbox(dfs, code_snippet)
                    
                    # Show changes
                    for name, df_new in result_dfs.items():
                        old_len = len(dfs[name])
                        new_len = len(df_new)
                        st.write(f"📊 {name}: {old_len} rows -> {new_len} rows")

                    zip_buffer = io.BytesIO()
                    with zipfile.ZipFile(zip_buffer, "w") as zf:
                        for fname, df in result_dfs.items():
                            buf = io.BytesIO()
                            df.to_excel(buf, index=False)
                            zf.writestr(fname, buf.getvalue())
                    
                    st.download_button("📥 Download ZIP", zip_buffer.getvalue(), "result.zip", "application/zip")
                except Exception as e:
                    st.error(f"Error: {e}")