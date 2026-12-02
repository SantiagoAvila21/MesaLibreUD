# Imagen de la aplicación Django (servida con gunicorn).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

# Número de workers de gunicorn (ajustable por variable de entorno; en una
# instancia pequeña como t2.micro conviene 1).
ENV GUNICORN_WORKERS=2

CMD ["sh", "-c", "exec gunicorn mesalibre.wsgi:application --bind 0.0.0.0:8000 --workers $GUNICORN_WORKERS --access-logfile -"]
