# Deployment Guide

This guide covers deploying CloudNova to production.

## Table of Contents

- [Prerequisites](#prerequisites)
- [Environment Configuration](#environment-configuration)
- [Docker Deployment](#docker-deployment)
- [Cloud Deployment](#cloud-deployment)
- [Reverse Proxy Setup](#reverse-proxy-setup)
- [SSL/HTTPS Configuration](#sslhttps-configuration)
- [Monitoring & Logging](#monitoring--logging)
- [Backup Strategy](#backup-strategy)
- [Security Checklist](#security-checklist)

## Prerequisites

### Infrastructure Requirements

- Linux server (Ubuntu 22.04 LTS recommended)
- Minimum 2GB RAM, 2 CPU cores
- 20GB disk space minimum
- Docker & Docker Compose installed
- Domain name configured
- SSL certificate (Let's Encrypt recommended)

### Required Services

- PostgreSQL 15+
- Redis 7+
- Nginx or similar reverse proxy

## Environment Configuration

### 1. Production Environment Variables

Create a `.env` file with production values:

```bash
# Database
POSTGRES_USER=cloudnova_prod
POSTGRES_PASSWORD=<STRONG_PASSWORD_HERE>
POSTGRES_DB=cloudnova_prod
POSTGRES_PORT=5432

# Redis
REDIS_PORT=6379
REDIS_PASSWORD=<STRONG_PASSWORD_HERE>

# Backend
BACKEND_PORT=8000
SECRET_KEY=<GENERATE_SECURE_SECRET_KEY>
ENVIRONMENT=production
LOG_LEVEL=warning
CORS_ORIGINS=https://yourdomain.com

# Frontend
FRONTEND_PORT=3000
VITE_API_URL=https://api.yourdomain.com
```

### 2. Generate Secure Secrets

```bash
# Generate SECRET_KEY (Python)
python -c "import secrets; print(secrets.token_urlsafe(64))"

# Generate PostgreSQL password
openssl rand -base64 32

# Generate Redis password
openssl rand -base64 32
```

## Docker Deployment

### 1. Build Production Images

```bash
# Build all images
docker-compose -f docker-compose.prod.yml build

# Or build individually
docker-compose -f docker-compose.prod.yml build backend
docker-compose -f docker-compose.prod.yml build frontend
```

### 2. Start Production Services

```bash
# Start in background
docker-compose -f docker-compose.prod.yml up -d

# View logs
docker-compose -f docker-compose.prod.yml logs -f

# Check status
docker-compose -f docker-compose.prod.yml ps
```

### 3. Database Migrations

```bash
# Run migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Create first superuser (if applicable)
docker-compose -f docker-compose.prod.yml exec backend python scripts/create_superuser.py
```

## Cloud Deployment

### AWS (ECS/Fargate)

1. **Push images to ECR**
   ```bash
   aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin <account>.dkr.ecr.us-east-1.amazonaws.com
   
   docker tag cloudnova-backend:latest <account>.dkr.ecr.us-east-1.amazonaws.com/cloudnova-backend:latest
   docker push <account>.dkr.ecr.us-east-1.amazonaws.com/cloudnova-backend:latest
   ```

2. **Set up RDS for PostgreSQL**
3. **Set up ElastiCache for Redis**
4. **Create ECS task definitions**
5. **Configure Application Load Balancer**
6. **Set up Auto Scaling**

### Google Cloud (Cloud Run)

1. **Build and push to GCR**
   ```bash
   gcloud builds submit --tag gcr.io/PROJECT-ID/cloudnova-backend
   gcloud builds submit --tag gcr.io/PROJECT-ID/cloudnova-frontend
   ```

2. **Deploy to Cloud Run**
   ```bash
   gcloud run deploy cloudnova-backend \
     --image gcr.io/PROJECT-ID/cloudnova-backend \
     --platform managed \
     --region us-central1 \
     --allow-unauthenticated
   ```

3. **Set up Cloud SQL for PostgreSQL**
4. **Set up Memorystore for Redis**

### DigitalOcean

1. **Create Droplet** (2GB RAM minimum)
2. **Install Docker & Docker Compose**
3. **Clone repository**
4. **Configure environment**
5. **Deploy with docker-compose.prod.yml**

## Reverse Proxy Setup

### Nginx Configuration

Create `/etc/nginx/sites-available/cloudnova`:

```nginx
# Backend API
server {
    listen 80;
    server_name api.yourdomain.com;
    
    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

# Frontend
server {
    listen 80;
    server_name yourdomain.com www.yourdomain.com;
    
    location / {
        proxy_pass http://localhost:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Enable the site:

```bash
sudo ln -s /etc/nginx/sites-available/cloudnova /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

## SSL/HTTPS Configuration

### Using Certbot (Let's Encrypt)

```bash
# Install Certbot
sudo apt install certbot python3-certbot-nginx

# Get certificate
sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com -d api.yourdomain.com

# Auto-renewal is configured automatically
# Test renewal
sudo certbot renew --dry-run
```

### Manual SSL Certificate

```nginx
server {
    listen 443 ssl http2;
    server_name yourdomain.com;
    
    ssl_certificate /path/to/certificate.crt;
    ssl_certificate_key /path/to/private.key;
    
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;
    ssl_prefer_server_ciphers on;
    
    # ... rest of configuration
}

# Redirect HTTP to HTTPS
server {
    listen 80;
    server_name yourdomain.com;
    return 301 https://$server_name$request_uri;
}
```

## Monitoring & Logging

### Docker Logs

```bash
# View logs
docker-compose -f docker-compose.prod.yml logs -f

# View specific service
docker-compose -f docker-compose.prod.yml logs -f backend

# Save logs to file
docker-compose -f docker-compose.prod.yml logs > logs.txt
```

### Application Monitoring

Recommended tools:
- **Sentry** - Error tracking
- **Datadog** - Full-stack monitoring
- **Prometheus + Grafana** - Metrics and visualization
- **ELK Stack** - Log aggregation

### Health Checks

Set up monitoring for:
- `GET /health` - Basic health
- `GET /health/ready` - Readiness (DB, Redis)

Configure alerts for downtime.

## Backup Strategy

### Database Backups

```bash
# Create backup script
cat > backup-db.sh << 'EOF'
#!/bin/bash
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR=/backups
CONTAINER_NAME=cloudnova-postgres-prod

docker exec $CONTAINER_NAME pg_dump -U cloudnova_prod cloudnova_prod > $BACKUP_DIR/backup_$TIMESTAMP.sql

# Keep only last 7 days
find $BACKUP_DIR -name "backup_*.sql" -mtime +7 -delete
EOF

chmod +x backup-db.sh

# Add to crontab (daily at 2 AM)
crontab -e
0 2 * * * /path/to/backup-db.sh
```

### Redis Backup

Redis AOF and RDB files are in the volume. Backup the volume:

```bash
docker run --rm --volumes-from cloudnova-redis-prod \
  -v /backups:/backup \
  alpine tar czf /backup/redis-backup.tar.gz /data
```

## Security Checklist

### Before Deployment

- [ ] Change all default passwords
- [ ] Generate strong SECRET_KEY
- [ ] Enable HTTPS/SSL
- [ ] Configure firewall (UFW, Security Groups)
- [ ] Set proper CORS origins
- [ ] Disable debug mode
- [ ] Set LOG_LEVEL to warning or error
- [ ] Review environment variables
- [ ] Enable rate limiting
- [ ] Configure security headers
- [ ] Set up database backups
- [ ] Enable monitoring and alerts
- [ ] Scan images for vulnerabilities
- [ ] Use non-root Docker users
- [ ] Keep dependencies updated

### Firewall Configuration

```bash
# UFW example
sudo ufw allow 22    # SSH
sudo ufw allow 80    # HTTP
sudo ufw allow 443   # HTTPS
sudo ufw enable
```

### Regular Maintenance

- Update dependencies monthly
- Review security advisories
- Rotate secrets quarterly
- Test backup restoration
- Monitor resource usage
- Check logs for anomalies

## Rollback Strategy

### Quick Rollback

```bash
# Stop current version
docker-compose -f docker-compose.prod.yml down

# Checkout previous version
git checkout <previous-commit>

# Deploy
docker-compose -f docker-compose.prod.yml up -d --build
```

### Database Rollback

```bash
# Restore from backup
docker exec -i cloudnova-postgres-prod psql -U cloudnova_prod cloudnova_prod < backup.sql
```

## Performance Optimization

### Backend
- Use Gunicorn with multiple workers
- Enable connection pooling
- Use Redis for caching
- Enable gzip compression
- Optimize database queries

### Frontend
- Enable CDN for static assets
- Configure browser caching
- Minify and bundle assets
- Use lazy loading
- Optimize images

### Database
- Create appropriate indexes
- Use connection pooling
- Regular VACUUM and ANALYZE
- Monitor slow queries

## Support

For deployment issues:
- Check logs: `docker-compose logs -f`
- Review SECURITY.md
- Open GitHub issue
- Contact support team

## Additional Resources

- [Docker Documentation](https://docs.docker.com/)
- [Nginx Documentation](https://nginx.org/en/docs/)
- [Let's Encrypt](https://letsencrypt.org/)
- [AWS ECS Documentation](https://aws.amazon.com/ecs/)
- [Google Cloud Run Documentation](https://cloud.google.com/run/docs)
