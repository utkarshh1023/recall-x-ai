# Deployment

## Status

The lite mode and the setup scripts were run from start to finish, on Linux and on a Windows 11 laptop. The API, worker, PostgreSQL, Qdrant server and Redis were run together
in production mode. **The Docker images have not been built yet**, because the build machine had no access to Docker Hub. The Compose files and the
Caddy configuration were validated. The `images` job in GitHub Actions builds and starts them, so check it after your first push.

## Local, without Docker

`setup.bat`, then `start.bat`. Data is in `data/`. Copy that folder, while RecallX is stopped, to back it up.

For development with live reload, use two terminals in the project folder:

```powershell
# Terminal 1: API on port 8000
cd backend
..\.venv\Scripts\python -m uvicorn app.main:app --reload

# Terminal 2: interface on port 5173 (needs Node.js 22)
cd frontend
npm ci
npm run dev
```

## Docker Compose

```bash
cp .env.example .env
# SECRET_KEY:         python -c "import secrets; print(secrets.token_urlsafe(48))"
# POSTGRES_PASSWORD:  python -c "import secrets; print(secrets.token_hex(24))"
docker compose up -d --build      # first build: 10 minutes or more
docker compose logs -f api worker
```

Open <http://localhost:8080>. The first start downloads the models into the `models` volume.

| Task | Command |
|---|---|
| Sample files for an account | copy `datasets` into the container, or upload them in the interface |
| Speech models | `docker compose exec worker python /srv/recallx/scripts/download_models.py --speech --target /models/speech` |
| More workers | `docker compose up -d --scale worker=3` |
| GPU | `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build` |
| Backup / restore | `scripts/backup.sh`, `scripts/restore.sh <folder>` |
| Make an administrator | `docker compose exec api python -m app.cli make-admin you@example.com` |

## AWS

One EC2 instance with Docker Compose is enough for a portfolio project, and the cheapest option that keeps every part visible.
Prices change: check the AWS calculator, and set a budget alert before you start.

1. **Instance**: Ubuntu 24.04, `t3.large` (8 GB; the API and the worker used about 1.2 GB each in a test, without speech), 40 GB gp3 disk with **encryption on**.
2. **Security group**: inbound 80 and 443 from anywhere, and nothing else. Use Session Manager for the terminal, so port 22 stays closed.
3. **Address**: attach an Elastic IP and point your domain's A record at it.
4. **On the instance**:

   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   git clone https://github.com/YOUR_NAME/recallx-ai.git && cd recallx-ai
   cp .env.example .env && nano .env
   ```

   Set `ENVIRONMENT=production`, `SECRET_KEY`, `POSTGRES_PASSWORD`, `SITE_ADDRESS=recall.example.com`,
   `PUBLIC_URL=https://recall.example.com`, `HTTP_PORT=80`, `HTTPS_PORT=443` and the `SMTP_*` values.

   ```bash
   sudo docker compose up -d --build
   ```

   Caddy requests the certificate by itself once the domain points to the instance.
5. **Language model**: this instance has no GPU, so use a hosted model or stay with extractive answers.
6. **Backups**: run `scripts/backup.sh` nightly with cron and copy the folder to a private S3 bucket through an instance role. Never put AWS keys on the server.
7. Stop the instance when you are not showing it.

**Growing up**: PostgreSQL moves to RDS, files to S3 behind `core/storage.py`, containers to ECS behind a load balancer, Qdrant to its own
instance or Qdrant Cloud, and workers scale with the number of queued jobs. The code changes only in `storage.py`.

## Something is wrong

| You see | Do this |
|---|---|
| Setup stops | read `setup.log` and `.tools/uv.log`, then run setup again; finished downloads are kept |
| "Storage folder … is already accessed by another instance" | RecallX is already running. Embedded Qdrant allows one process, so stop it before using `app.cli reindex` or `demo` |
| Model download fails | check the connection to huggingface.co and run `python scripts/download_models.py` again |
| "The language model … is not reachable" | start Ollama and run `ollama list`; the name in Settings must match exactly |
| "Speech models are not installed" | run `setup.bat -Speech`, then "Read again" on the document |
| Port 8000 is taken | `start.ps1` moves to the next free port and prints it. To choose one: `powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Port 8010` |
| `torch.cuda.is_available()` is False | run `setup.bat -Gpu` and update the NVIDIA driver |
