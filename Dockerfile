# Without the small browser: containers block the sandbox it needs, and it opens pages nobody has checked.
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 AXIOM_BIND=0.0.0.0 PORT=8787
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip uninstall --yes playwright
COPY server.py ./
COPY engine ./engine
COPY web ./web
RUN useradd --create-home axiom
USER axiom
EXPOSE 8787
CMD ["python", "server.py"]
