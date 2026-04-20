FROM python:3.11-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends default-jre-headless procps && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pyspark==3.5.1 requests

WORKDIR /app
COPY streaming_alerts.py .
COPY batch_aggregations.py .

ENV PYSPARK_PYTHON=python3

CMD ["bash", "-c", \
     "spark-submit --master local[2] --packages org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.1 /app/streaming_alerts.py"]
