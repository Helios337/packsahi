FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY web web
COPY samples samples
COPY eval/results.json eval/results.json
# Load the text reader once while building, so any model download happens now and not during a visitor's upload
RUN python -c "import numpy as np; from app import read; read.ocr(np.full((80, 200, 3), 255, 'uint8'))" && useradd --no-create-home packsahi
USER packsahi
ENV PORT=8080
# Behind a host's proxy every visitor has the proxy's address, so the upload limit would lock everyone out together.
# shortcut: believes the address any caller sends, set this to the proxy's own address if the AI key ever has no spending limit
ENV FORWARDED_ALLOW_IPS=*
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port $PORT"]
