#!/bin/bash
set -e

echo "Pulling latest code..."
git pull origin main

echo "Rebuilding and restarting container..."
docker compose down
docker compose up -d --build

echo "Deploy complete. Container status:"
docker compose ps
