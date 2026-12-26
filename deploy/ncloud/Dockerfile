# Muse·Claude 그룹 채팅 전용. astral 과 같은 바탕 이미지라 디스크를 덜 쓴다.
FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Seoul
WORKDIR /app
COPY deploy/ncloud/requirements.txt ./
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY reels/__init__.py reels/config.py ./reels/
COPY group ./group
USER 10002:10002
CMD ["python", "-m", "group", "web", "--lan", "--port", "8000"]
