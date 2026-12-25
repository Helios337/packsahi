FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY web web
COPY samples samples
COPY eval/results.json eval/results.json
# Load the text reader once while building. It cuts the text finder into parts (app/finder.py), which takes more memory than a free plan has
RUN python -c "import numpy as np; from app import read; read.ocr(np.full((80, 200, 3), 255, 'uint8'))" && useradd --no-create-home packsahi
USER packsahi
ENV PORT=8080
# Give memory back to the system after each photo. Without this the app grows past the 512 MB of a free plan
ENV MALLOC_ARENA_MAX=1 MALLOC_MMAP_THRESHOLD_=65536 MALLOC_TRIM_THRESHOLD_=65536
# NumPy starts a thread for every core of the host, and nothing here needs them
ENV OPENBLAS_NUM_THREADS=1
# Behind a host's proxy every visitor has the proxy's address, so the upload limit would lock everyone out together.
# shortcut: believes the address any caller sends, set this to the proxy's own address if the AI key ever has no spending limit
ENV FORWARDED_ALLOW_IPS=*
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port $PORT"]
