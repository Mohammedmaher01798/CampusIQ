# PostgreSQL 17 + pgvector.
# The plan named pgvector/pgvector:pg16; Docker Hub is unreachable from the team
# laptop network, so we extend the locally available official postgres:17.11 image
# with the PGDG pgvector package. Same extension, same SQL.
FROM postgres:17.11
RUN apt-get update -qq \
    && apt-get install -y --no-install-recommends postgresql-17-pgvector \
    && rm -rf /var/lib/apt/lists/*
