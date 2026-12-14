FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=America/Guayaquil

RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Drivers de BD: oracledb (modo thin, sin Instant Client). Para otro motor, agregar su driver a requirements.txt
# y, si lo pide, sus librerías de sistema aquí (p. ej. unixodbc para SQL Server).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY sql ./sql

ENV SQL_DIR=/app/sql/erp_finan_oracle \
    LOG_DIR=/app/logs

VOLUME /app/logs

ENTRYPOINT ["python", "-m", "app.entrypoint.main"]
CMD ["procesar"]
