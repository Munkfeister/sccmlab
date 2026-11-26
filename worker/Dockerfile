FROM registry.access.redhat.com/ubi9/python-312

WORKDIR /opt/metrics-worker

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

USER 1001

EXPOSE 8000

ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "app.main"]
