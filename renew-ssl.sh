#!/bin/bash
echo "Renewing SSL certificate for job.example.com..."

# Run certbot renewal using message-scheduler's certbot volumes
docker run --rm \
    -v message-scheduler_certbot_webroot:/var/www/certbot \
    -v message-scheduler_certbot_certs:/etc/letsencrypt \
    certbot/certbot renew --quiet --deploy-hook "/usr/bin/docker exec message-scheduler-nginx-1 nginx -s reload"

echo "SSL renewal complete. Nginx reloaded."
