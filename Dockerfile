FROM python:3.11-slim

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt aiofiles

COPY backend/ ./backend/
COPY frontend/ ./frontend/

# Serve frontend as static files from the same FastAPI process
RUN echo "from fastapi.staticfiles import StaticFiles\nfrom backend.main import app\napp.mount('/', StaticFiles(directory='frontend', html=True), name='frontend')" > serve.py

EXPOSE 8080

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8080"]
