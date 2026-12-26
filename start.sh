#!/bin/bash
set -e

echo "Starting jobtracker services..."

# Start docker-compose services
cd /home/user/jobTracker
docker-compose up -d

# Wait for web container to be ready
echo "Waiting for web container..."
sleep 5

# Run migrations
echo "Running migrations..."
docker-compose exec -T web python manage.py migrate

# Connect to message-scheduler network for nginx proxy
echo "Connecting to message-scheduler network..."
docker network connect message-scheduler_default jobtracker-web-1 2>/dev/null || true

# Verify connection
if docker network inspect message-scheduler_default | grep -q jobtracker-web-1; then
    echo "Connected to message-scheduler network"
else
    echo "Warning: Could not connect to message-scheduler network"
fi

# Test the endpoint
echo "Testing endpoint..."
sleep 2
if curl -sf https://job.example.com/ > /dev/null; then
    echo "JobTracker is live at https://job.example.com/"
else
    echo "Warning: Could not reach https://job.example.com/"
fi

echo "Done!"
