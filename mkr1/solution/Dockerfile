FROM python:3.12-slim
# Для PDF (SEND_PDF=1) розкоментуй:
# RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer fonts-dejavu && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "bot.py"]
