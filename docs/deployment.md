# Deployment

Pick one. Both give a public HTTPS address.

| | A. Your own server | B. Render |
|---|---|---|
| Good for | the full setup: PostgreSQL, Qdrant, Redis, separate worker | the fewest steps: click, no terminal |
| You run | `./deploy.sh` | nothing, Render reads `render.yaml` |
| Memory | 8 GB recommended, 4 GB minimum | 2 GB (the `standard` plan) |
| Storage | PostgreSQL and Qdrant server | SQLite and embedded Qdrant on one disk |

**Vercel, Netlify and free 512 MB plans cannot run this app.** PyTorch and the search models need about 1.7 GB of memory, a process
that keeps running, and a disk. Prices change, so check the provider's page and set a budget alert first.

Every push is tested in GitHub Actions: the `server` job runs `deploy.sh`, asks a question, takes a backup and restores it; the
`all-in-one` job runs the single container with 2 GB of memory. They use `localhost`; the certificate for a public address
can only be checked on your server, which is what step 5 is for.

## A. Your own server (AWS EC2 or any Ubuntu server)

1. **Create the server**: Ubuntu 24.04, x86, 8 GB of memory (`m7i-flex.large` on AWS), 40 GB disk with encryption on.
2. **Open the ports** 80 and 443 to everyone. On AWS that is the security group. For the terminal use *EC2 Instance Connect*, or allow port 22 from your own address only.
3. **Keep the address**: on AWS attach an Elastic IP, otherwise the address changes when the server stops.
4. **In the server's terminal**:

   ```bash
   git clone https://github.com/utkarshh1023/recall-x-ai.git
   cd recall-x-ai
   ./deploy.sh
   ```

   It installs Docker, creates `.env` with random secrets, builds, starts, and prints the address, for example
   `https://13-201-5-9.sslip.io`. That is a free name that points to your IP address, so HTTPS works without buying a domain.
   With your own domain, point its A record at the server first, then run `./deploy.sh recall.example.com`.
5. **Check it**: `python3 scripts/smoke_test.py https://your-address`. It makes a throwaway account, asks a question and deletes the account.
6. **Create your account** in the browser. Then close sign-up: set `ALLOW_REGISTRATION=false` in `.env` and run `./deploy.sh` again.

| Later | Command (in the project folder, with `sudo` if Docker asks for it) |
|---|---|
| Update | `git pull && ./deploy.sh` |
| See the logs | `docker compose logs -f api worker` |
| Backup / restore | `scripts/backup.sh`, `scripts/restore.sh backups/<folder>` |
| Nightly backup | `sudo crontab -e`, then `0 2 * * * /home/ubuntu/recall-x-ai/scripts/backup.sh`. Copy the folder to another place too |
| Make an administrator | `docker compose exec api python -m app.cli make-admin you@example.com` |
| Speech models | `docker compose exec worker python /srv/recallx/scripts/download_models.py --speech --target /models/speech` |
| Stop / start | `docker compose stop`, `docker compose start` |

`docker compose down -v` deletes all data.

## B. Render

1. Push the repository to GitHub.
2. On [dashboard.render.com](https://dashboard.render.com) choose **New > Blueprint** and pick the repository. Render reads `render.yaml`.
3. Press **Apply** and wait for the first build. The address is shown at the top of the service.
4. Create your account, then set `ALLOW_REGISTRATION` to `false` under **Environment**.

Everything is on the disk at `/data`. Keep one instance: SQLite and the embedded vector store allow one process. Large scanned PDFs can
exceed 2 GB; then choose a bigger plan.

**Any other host that runs a Dockerfile** (Railway, Fly.io, a home server) works the same way: mount a disk at `/data` and give it 2 GB
or more. The container listens on `PORT` (8000 by default) and must be behind HTTPS, because the sign-in cookie is only sent over HTTPS.

```bash
docker build -t recallx .
docker run -d --name recallx --restart unless-stopped -p 8000:8000 -v recallx:/data recallx
```

## Optional settings

Put them in `.env` (server) or under Environment (Render), then deploy again.

| For | Set |
|---|---|
| Written answers instead of quoted sentences | `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` from any hosted provider. Questions and matching passages are then sent to it |
| "Forgot password" e-mails | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` |
| Bigger uploads | `MAX_UPLOAD_MB` |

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

## Docker Compose on your own computer

```bash
cp .env.example .env     # fill in SECRET_KEY and POSTGRES_PASSWORD
docker compose up -d --build
```

Open <http://localhost:8080>. With an NVIDIA card:
`docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build`.

## Growing up

PostgreSQL moves to a managed service, files to S3 behind `core/storage.py`, containers to ECS or Kubernetes behind a load balancer, Qdrant
to its own server, and workers scale with the queue (`docker compose up -d --scale worker=3`). The code changes only in `storage.py`.

## Something is wrong

| You see | Do this |
|---|---|
| `deploy.sh`: "does not answer yet" | open ports 80 and 443, check the A record, run it again. `docker compose logs web` shows the certificate request |
| Signed out after every reload on a server | the page is open over `http://`. Use the `https://` address |
| "New accounts are closed on this site" | `ALLOW_REGISTRATION=true`, deploy again, create the account, close it again |
| The container restarts, or the log says "Killed" | not enough memory: 2 GB for the single container, 4 GB for the server setup |
| `deploy.sh`: "port 80 is already used" | another web server runs there: `sudo systemctl disable --now apache2 nginx` |
| Setup stops | read `setup.log` and `.tools/uv.log`, then run setup again; finished downloads are kept |
| "Storage folder … is already accessed by another instance" | RecallX is already running. Embedded Qdrant allows one process, so stop it before using `app.cli reindex` or `demo` |
| Model download fails | check the connection to huggingface.co and run `python scripts/download_models.py` again |
| "The language model … is not reachable" | start Ollama and run `ollama list`; the name in Settings must match exactly |
| "Speech models are not installed" | run `setup.bat -Speech`, then "Read again" on the document |
| Port 8000 is taken | `start.ps1` moves to the next free port and prints it. To choose one: `powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Port 8010` |
| `torch.cuda.is_available()` is False | run `setup.bat -Gpu` and update the NVIDIA driver |
