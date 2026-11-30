"""Проверка здоровья контейнера: файл-пульс (его пишет бот) должен обновляться не реже раза в 2 минуты."""
import os
import sys
import time

path = os.path.join(os.getenv("LOG_DIR", "logs"), ".alive")
try:
    age = time.time() - os.path.getmtime(path)
except OSError:
    sys.exit(1)
sys.exit(0 if age < 120 else 1)