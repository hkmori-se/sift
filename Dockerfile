# Для сервера/VPS: docker build -t sift . && docker run -d -p 8765:8765 -v sift-data:/data -e WEB_PASSWORD=придумайте sift
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sift ./sift
# run as an ordinary user, not root
RUN useradd --create-home --uid 1000 sift && mkdir -p /data && chown sift:sift /data
USER sift
ENV SIFT_DATA=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8765
CMD ["python", "-m", "sift", "--data", "/data", "--host", "0.0.0.0", "--no-browser"]
