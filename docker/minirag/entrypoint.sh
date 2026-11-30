#!/bin/bash
set -e

echo "Running database migrations..."
cd /app/models/schemes/minirag/
alembic upgrade head
cd /app

exec "$@"