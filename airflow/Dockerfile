FROM apache/airflow:2.8.1-python3.11

USER airflow
RUN pip install --no-cache-dir \
    minio==7.2.3 \
    requests>=2.31.0 \
    clickhouse-connect>=0.7.0 \
    pandas>=2.1.0 \
    pyarrow>=14.0.0
