FROM python:3.11-slim

WORKDIR /app

# Sistem bağımlılıkları: Playwright (Chromium) ve gerekli libs
RUN apt-get update && apt-get install -y \
    libglib2.0-0 \
    libnss3 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    libpango-1.0-0 \
    libcairo2 \
    libgtk-3-0 \
    fonts-liberation \
    wget \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Python bağımlılıkları
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Proje dosyaları
COPY . .

# Playwright Chromium kurulumu (Render'de gerekli)
RUN playwright install chromium --with-deps

# Port
EXPOSE 10000

# Başlatma komutu
CMD ["python", "app.py"]
