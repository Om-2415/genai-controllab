FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY northwind_hr.py handbook.json ./
EXPOSE 9100
CMD ["uvicorn", "northwind_hr:app", "--host", "0.0.0.0", "--port", "9100"]
