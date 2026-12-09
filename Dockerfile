FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 JOUST_ENV=staging JOUST_ROLE=foundation
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/* \
    && groupadd --system joust && useradd --system --gid joust --home-dir /app joust
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=joust:joust . .
USER joust
CMD ["python", "-m", "hosting"]
