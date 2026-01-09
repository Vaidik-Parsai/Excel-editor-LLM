import streamlit as st
import polars as pl
import google.generativeai as genai
import io, zipfile, re, os, shutil, sys, tempfile, subprocess, textwrap

# --- 1. CONFIGURATION ---
st.set_page_config(page_title="Nitro AI Processor 2026", layout="wide")

def clean_llm_response(response_text):
    """Extracts pure Python code and ensures no markdown remains."""
    match = re.search(r'```python\s*(.*?)```', response_text, re.DOTALL)
    if match: 
        return match.group(1).strip()
    match = re.search(r'```\s*(.*?)```', response_text, re.DOTALL)
    return match.group(1).strip() if match else response_text.strip()

def run_nitro_execution(dfs_dict, code_snippet):
    temp_dir = tempfile.mkdtemp()
    try:
        input_map = {}
        for name, df in dfs_dict.items():
            safe_name = re.sub(r'[^\w\-_\.]', '_', name) + ".parquet"
            df.write_parquet(os.path.join(temp_dir, safe_name))
            input_map[safe_name] = name

        # Add a local import to the AI's snippet just in case
        safe_snippet = "import polars as pl\n" + code_snippet
        indented_code = textwrap.indent(safe_snippet, '        ')

        executor_script = f"""
import os, sys, traceback

def main():
    # Local import is the "Bulletproof" way to fix UnboundLocalError
    import polars as pl 
    
    # Load all files using the Rust-backed Polars engine
    dfs = {{f: pl.read_parquet(f) for f in os.listdir('.') if f.endswith('.parquet')}}
    
    try:
{indented_code}
        
        if 'transform_data' in locals():
            dfs = transform_data(dfs)
        
        # Save results back to Parquet
        for name, df in dfs.items():
            if isinstance(df, pl.DataFrame):
                df.write_parquet(name.replace(".parquet", "_out.parquet"))
                
    except Exception:
        # Catch the error and print it so it shows up in your 'logs' variable
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__": 
    main()
"""
        with open(os.path.join(temp_dir, 'executor.py'), 'w', encoding='utf-8') as f:
            f.write(executor_script)

        # Execute
        result = subprocess.run([sys.executable, 'executor.py'], cwd=temp_dir, capture_output=True, text=True)
        
        output_dfs = {}
        for f in os.listdir(temp_dir):
            if f.endswith('_out.parquet'):
                original_key = input_map.get(f.replace("_out.parquet", ".parquet"))
                import polars as pl
                output_dfs[original_key] = pl.read_parquet(os.path.join(temp_dir, f))
        
        return output_dfs, result.stdout + "\n" + result.stderr

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

        
def get_transformation_code(user_instruction, file_info_dict, api_key):
    """Requests POLARS-specific code from Gemini 3 Flash."""
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel('gemini-3-flash-preview') 
    
    context_str = ""
    for name, info in file_info_dict.items():
        context_str += f"\nFile: '{name}' | Cols: {info['columns']}\n"

    prompt = f"""
    You are a Data Engineer. Write a Python function `transform_data(dfs)` using the POLARS library.
    
    CONTEXT: {context_str}
    USER REQUEST: "{user_instruction}"
    
    STRICT RULES:
    1. 'dfs' is a dictionary of Polars DataFrames.
    2. Use POLARS syntax (e.g., df.filter(pl.col('name') != 'value')).
    3. To clean strings: `df.with_columns(pl.col(pl.Utf8).str.strip_chars())`.
    4. To delete rows: `df = df.filter(...)`.
    5. Return the updated 'dfs' dictionary.
    6. OUTPUT ONLY PURE PYTHON CODE. NO EXPLANATIONS.
    """
    try:
        response = model.generate_content(prompt)
        return clean_llm_response(response.text)
    except Exception as e:
        return f"# Error: {e}"

# --- 3. UI ---
st.title("🚀 Nitro AI Processor (Polars & Calamine)")
st.markdown("This version uses Rust-based engines for maximum speed.")

api_key = st.sidebar.text_input("Gemini API Key", type="password")

if api_key:
    uploaded_files = st.file_uploader("Upload Files", accept_multiple_files=True)
    instruction = st.text_area("What should the AI do?", value="Delete rows where Ward No is Ward-36")

    if st.button("Run Transformation"):
        if not uploaded_files:
            st.error("Upload at least one file.")
            st.stop()

        dfs = {}
        file_info = {}
        
        with st.status("⚡ Nitro Processing...", expanded=True) as status:
            # 1. Faster Reading
            status.write("📖 Reading files with Calamine...")
            for up_file in uploaded_files:
                if up_file.name.endswith('.csv'):
                    df = pl.read_csv(up_file.read())
                else:
                    # Calamine engine is significantly faster for Excel
                    df = pl.read_excel(up_file.read(), engine="calamine")
                dfs[up_file.name] = df
                file_info[up_file.name] = {"columns": df.columns}

            # 2. AI Coding
            status.write("🧠 AI Writing Polars Code...")
            code_snippet = get_transformation_code(instruction, file_info, api_key)
            with st.expander("View Polars Code"):
                st.code(code_snippet, language='python')

            # 3. High Speed Execution
            status.write("⚙️ Executing Rust-backed Subprocess...")
            result_dfs, logs = run_nitro_execution(dfs, code_snippet)
            
            if result_dfs:
                status.update(label="✅ Success!", state="complete")
                
                # Show results and row counts
                for name, df_new in result_dfs.items():
                    st.write(f"**{name}**: {len(dfs[name])} ➝ {len(df_new)} rows")
                
                # 4. Fast Zip Packaging
                zip_buffer = io.BytesIO()
                with zipfile.ZipFile(zip_buffer, "w") as zf:
                    for fname, df in result_dfs.items():
                        buf = io.BytesIO()
                        # Polars to_excel uses xlsxwriter under the hood
                        df.write_excel(buf)
                        zf.writestr(fname.replace(".csv", ".xlsx"), buf.getvalue())
                
                st.download_button(
                    label="📥 Download Processed Files",
                    data=zip_buffer.getvalue(),
                    file_name="nitro_results.zip",
                    mime="application/zip"
                )
            else:
                status.update(label="❌ Error", state="error")
                st.error("Transformation failed. Check the logs below.")
                st.text(logs)