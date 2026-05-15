# ── Stage 1: base image ───────────────────────────────────────────────────────
FROM python:3.12-slim

# Metadata
LABEL maintainer="you@example.com"
LABEL description="Subdomain Enumerator – DNS brute-force tool"

# ── System deps ───────────────────────────────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
        dnsutils \
    && rm -rf /var/lib/apt/lists/*

# ── Working directory ─────────────────────────────────────────────────────────
WORKDIR /app

# ── Python deps ───────────────────────────────────────────────────────────────
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── App files ─────────────────────────────────────────────────────────────────
COPY enumerator.py .
COPY wordlist.txt  .

# ── Default entrypoint ────────────────────────────────────────────────────────
# Users pass the domain (and any flags) as docker run arguments:
#   docker run subenum example.com -t 100 -o /results/out.txt
ENTRYPOINT ["python", "enumerator.py"]
CMD ["--help"]
