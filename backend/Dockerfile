FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN adduser --disabled-password --gecos "" appuser
# 衣橱图片落盘目录（BE-04）：预建并归属 appuser，命名卷首次挂载时沿用该归属
RUN mkdir -p /data/uploads && chown -R appuser:appuser /data

ENV UPLOADS_DIR=/data/uploads

COPY requirements.txt ./
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --no-cache-dir -i ${PIP_INDEX_URL} -r requirements.txt

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

USER appuser

EXPOSE 8000

# 先迁移到最新版本，再启动 API；容器重启不会重复建表
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
