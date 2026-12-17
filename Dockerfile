# Build stage
FROM python:3.13.15-alpine3.24 AS builder

WORKDIR /app

RUN apk add --no-cache gcc musl-dev postgresql-dev

COPY /project_management/requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt
#Final stage
FROM python:3.13.15-alpine3.24
WORKDIR /app
RUN apk add --no-cache libpq
COPY --from=builder /root/.local /root/.local

COPY . .

ENV PATH=/root/.local/bin:$PATH
EXPOSE 8000
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-4} --no-access-log --backlog 2048"]