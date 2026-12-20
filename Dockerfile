# ---------------------------------------------------------------
# Dockerfile = the recipe that builds the image of this project.
# Each line below is one step of the recipe.
# ---------------------------------------------------------------

# 1. FROM: start from a ready-made small Linux that already has Python 3.12.
FROM python:3.12-slim

# 2. ENV: two small settings for Python (no junk .pyc files, logs appear immediately).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 3. WORKDIR: make /app the working folder inside the container (like "cd /app").
WORKDIR /app

# 4. COPY requirements first, then install.
#    Docker remembers finished steps. Because this step comes BEFORE copying the code,
#    changing your code does not re-install everything, so rebuilds are fast.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 5. COPY the project files into the image.
COPY app ./app
COPY static ./static

# 6. Run as a normal user instead of root (safer).
RUN useradd --create-home appuser
USER appuser

# 7. EXPOSE: the app listens on port 8000 inside the container.
EXPOSE 8000

# 8. HEALTHCHECK: Docker asks the app "are you OK?" every 30 seconds.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')" || exit 1

# 9. CMD: the command that starts the server when the container starts.
#    0.0.0.0 means "accept connections from outside the container".
#    The Groq key is NOT stored here. You pass it when you run the container.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
