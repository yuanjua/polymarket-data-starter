FROM python:3.11-slim

RUN pip install --no-cache-dir dbt-core==1.7.8 dbt-clickhouse==1.7.2 "protobuf<5"

WORKDIR /dbt
COPY . /dbt

ENTRYPOINT ["dbt"]
CMD ["run"]
