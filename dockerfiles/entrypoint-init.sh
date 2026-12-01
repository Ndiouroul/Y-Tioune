#!/bin/bash
set -e

echo ">>> Creating database if not exists..."
python3 - <<PYEOF
import psycopg2, os
conn = psycopg2.connect(
    host=os.environ['AIRFLOW_HOST'],
    user=os.environ['AIRFLOW_USER'],
    password=os.environ['AIRFLOW_PASSWORD'],
    dbname='postgres'
)
conn.autocommit = True
cur = conn.cursor()
cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (os.environ['AIRFLOW_DB'],))
if not cur.fetchone():
    cur.execute("CREATE DATABASE " + os.environ['AIRFLOW_DB'])
    print('>>> Database created.')
else:
    print('>>> Database already exists.')
conn.close()
PYEOF

echo ">>> Fixing permissions..."
mkdir -p /opt/airflow/logs
chmod -R 775 /opt/airflow/logs
chown -R 50000:0 /opt/airflow/logs

echo ">>> Running DB migrate..."
airflow db migrate

echo ">>> Init done."
