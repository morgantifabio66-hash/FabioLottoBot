FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Expose port (Render/Railway set PORT env)
EXPOSE 8000
CMD ["python", "FabioLottoBot_webhook.py"]
