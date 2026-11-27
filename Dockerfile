FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV JARVIS_CLOUD_MODE=true
EXPOSE 7331
CMD ["python", "cloud_runner.py"]
