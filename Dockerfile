FROM python:3.10-slim
WORKDIR /app
RUN pip install pandas openpyxl numpy
# This container stays idle until we give it a command
CMD ["python", "transform_script.py"]
