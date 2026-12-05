FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 120 --retries 5 -r requirements.txt
COPY . .
RUN useradd -m ams && mkdir -p /app/media && chown ams /app/media
USER ams
EXPOSE 8000
CMD ["gunicorn", "ams.wsgi", "-b", "0.0.0.0:8000", "-w", "4", "--access-logfile", "-"]
