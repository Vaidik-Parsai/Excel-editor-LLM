import google.generativeai as genai # Replace with your key

genai.configure(api_key="AIzaSyA3tKPYH7j0zjKtAVAr_NltmDaXpSvVCPU")
for m in genai.list_models():
    if 'generateContent' in m.supported_generation_methods:
        print(f"ID: {m.name}")


