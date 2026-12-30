FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# Optional local wheel mirror for offline classroom builds.
ARG PIP_FIND_LINKS
ARG PIP_NO_INDEX
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check

COPY app.py converter.py ./
USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=6 \
    CMD ["python", "-c", "from urllib.request import urlopen; import json; assert json.load(urlopen('http://127.0.0.1:8000/health', timeout=3)) == {'status':'ok'}"]

# One worker shares the in-process Prometheus registry across its threads.
CMD ["gunicorn", "--no-control-socket", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "app:app"]
