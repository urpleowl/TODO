# Используем официальный образ Python
FROM python:3.11-slim

# Устанавливаем рабочую директорию
WORKDIR /app

# Копируем ТОЛЬКО requirements.txt
COPY requirements.txt .

# Устанавливаем зависимости
RUN pip install --no-cache-dir -r requirements.txt

# Копируем ОСТАЛЬНОЙ код (включая папку app/, lab.db и т.д.)
COPY . .

# Открываем порт
EXPOSE 8000

# Запускаем через python -m (надёжнее на Windows)
CMD ["python", "-m", "uvicorn", "app.app_main:app", "--host", "0.0.0.0", "--port", "8000"]