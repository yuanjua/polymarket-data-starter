#!/bin/bash
set -e

echo "Waiting for ClickHouse to be ready..."
until clickhouse-client --query "SELECT 1" > /dev/null 2>&1; do
    sleep 1
done

echo "Running init SQL..."
clickhouse-client --multiquery < /init-scripts/01_create_tables.sql
echo "ClickHouse init complete."
