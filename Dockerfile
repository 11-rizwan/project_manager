FROM python:3.13.15-slim-bookworm

WORKDIR /app

COPY /project_management/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD uvicorn main:app --host 0.0.0.0 --port 8000