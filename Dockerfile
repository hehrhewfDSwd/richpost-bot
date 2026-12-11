# syntax=docker/dockerfile:1
FROM python:3.12-slim

# ffmpeg нужен для media.convert_to_mp3 (конвертация аудио/голосовых в mp3
# перед загрузкой на хостинг — без него аудио-блоки, кроме уже готовых
# .mp3, не будут работать).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Небуферизованный вывод — логи сразу видны в Railway.
ENV PYTHONUNBUFFERED=1

# Бот работает через long polling — публичный порт не обязателен, но если
# в проекте есть webapp/ (Mini App) и задана переменная PORT, main.py сам
# поднимет aiohttp-сервер на этом порту (см. main.py).
CMD ["python", "main.py"]
