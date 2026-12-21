# Chess Explainer for Google Cloud Run (or any container host).
# Build:  docker build -t chess-explainer .
# Run:    docker run --rm -p 8080:8080 -e CHESS_EXPLAINER_PASSWORD=secret chess-explainer
# Deploy: see docs/deploy-cloud-run.md

# --- 1. the web app ---------------------------------------------------------------
# ANALYSIS=browser (the default) builds the app that analyses games on the visitor's own device; the server then
# only serves files and checks the password. ANALYSIS=server builds the app that asks this server to analyse.
FROM node:22-slim AS web
ARG ANALYSIS=browser
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
# The browser build packs the explainer's Python source into the app.
COPY chess_explainer/ ../chess_explainer/
# vite.config.ts writes the build to ../chess_explainer/webapp
RUN VITE_ANALYSIS="${ANALYSIS}" npm run build

# --- 2. Stockfish -------------------------------------------------------------------
FROM python:3.12-slim AS stockfish
# avx2 runs on practically every cloud CPU; if the container ever dies with "illegal
# instruction", rebuild with --build-arg STOCKFISH_ARCH=x86-64-sse41-popcnt
ARG STOCKFISH_VERSION=sf_17.1
ARG STOCKFISH_ARCH=x86-64-avx2
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL -o /tmp/stockfish.tar \
      "https://github.com/official-stockfish/Stockfish/releases/download/${STOCKFISH_VERSION}/stockfish-ubuntu-${STOCKFISH_ARCH}.tar" \
    && tar -xf /tmp/stockfish.tar -C /tmp \
    && install -m 0755 "/tmp/stockfish/stockfish-ubuntu-${STOCKFISH_ARCH}" /usr/local/bin/stockfish \
    && /usr/local/bin/stockfish quit

# --- 3. lc0 and the Maia weights (the optional human-move model) ----------------------
# Built CPU-only: with blas=true and no OpenBLAS/MKL/DNNL, lc0 uses Eigen (it has no "eigen"
# option). Not --buildtype=release, which adds -march=native for the build machine's CPU: this
# targets x86-64-v3 (AVX2, like the Stockfish binary above) so it runs on any Cloud Run CPU.
# The weights are the Maia networks trained on human games. The explainer works without them:
# set MAIA_LEVELS="" below to leave the model out entirely.
FROM python:3.12-slim AS lc0
ARG LC0_VERSION=v0.31.2
ARG MAIA_LEVELS="1100 1500 1900"
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential meson ninja-build git curl ca-certificates libeigen3-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch "${LC0_VERSION}" --recurse-submodules --shallow-submodules \
      https://github.com/LeelaChessZero/lc0 /src/lc0 \
    && cd /src/lc0 \
    && meson setup build/docker -Dblas=true -Dopenblas=false -Dmkl=false -Ddnnl=false -Daccelerate=false \
         -Dopencl=false -Dgtest=false -Doptimization=3 -Ddebug=false -Db_ndebug=true \
         -Dcpp_args=-march=x86-64-v3 \
    && ninja -C build/docker lc0 \
    && install -s -m 0755 build/docker/lc0 /usr/local/bin/lc0 \
    && printf 'uci\nquit\n' | /usr/local/bin/lc0 | grep -q uciok
RUN mkdir -p /opt/maia && for level in ${MAIA_LEVELS}; do \
      curl -fsSL -o "/opt/maia/maia-${level}.pb.gz" \
        "https://github.com/CSSLab/maia-chess/releases/download/v1.0/maia-${level}.pb.gz"; \
    done

# --- 4. the Maia-3 weights (the newer human-move model, used instead of Maia-1) ------------
# Set MAIA3=0 to leave Maia-3 out: the server then uses the Maia-1 networks above.
FROM python:3.12-slim AS maia3
ARG MAIA3=1
ARG MAIA3_REVISION=b6559de2398d7140b985f28fd2c19fb5e47ddabe
ARG MAIA3_SHA256=ba14208b2992d85502f5fb501934abf6aaaeb355e9f3fdf90e326911f562524f
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /opt/maia3 && if [ "${MAIA3}" = 1 ]; then \
      curl -fsSL -o /opt/maia3/maia3-5m.pt \
        "https://huggingface.co/UofTCSSLab/Maia3-5M/resolve/${MAIA3_REVISION}/maia3-5m.pt" \
      && echo "${MAIA3_SHA256}  /opt/maia3/maia3-5m.pt" | sha256sum -c -; \
    fi

# --- 5. the server --------------------------------------------------------------------
FROM python:3.12-slim
WORKDIR /app
COPY --from=stockfish /usr/local/bin/stockfish /usr/local/bin/stockfish
COPY --from=lc0 /usr/local/bin/lc0 /usr/local/bin/lc0
COPY --from=lc0 /opt/maia /opt/maia
COPY pyproject.toml README.md ./
COPY chess_explainer/ chess_explainer/
COPY --from=web /src/chess_explainer/webapp chess_explainer/webapp
COPY --from=maia3 /opt/maia3 /opt/maia3
RUN pip install --no-cache-dir . && useradd --create-home app
# Maia-3 (AGPL-3.0) runs as its own process, chess_explainer/maia3_bridge.py, with CPU-only PyTorch.
ARG MAIA3=1
ARG MAIA3_COMMIT=1e13597c42d4858b7cfd7cfdae01e297263364b2
RUN if [ "${MAIA3}" = 1 ]; then \
      pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
      && pip install --no-cache-dir numpy \
      && pip install --no-cache-dir --no-deps "https://github.com/CSSLab/maia3/archive/${MAIA3_COMMIT}.tar.gz"; \
    fi
USER app
ENV PYTHONUNBUFFERED=1 STOCKFISH_PATH=/usr/local/bin/stockfish \
    CHESS_EXPLAINER_LC0=/usr/local/bin/lc0 CHESS_EXPLAINER_MAIA_DIR=/opt/maia \
    CHESS_EXPLAINER_MAIA3=/opt/maia3/maia3-5m.pt

# Cloud Run sets PORT. WORKERS is the number of Stockfish processes: give it the number of
# CPUs the service has (--cpu 4 means WORKERS=4). Set CHESS_EXPLAINER_PASSWORD to ask for a
# password. Games are never stored (--no-cache), and --public applies the limits.
CMD exec chess-explainer serve --host 0.0.0.0 --port "${PORT:-8080}" \
    --workers "${WORKERS:-4}" --public --trust-proxy --no-cache
