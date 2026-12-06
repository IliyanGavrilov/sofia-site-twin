FROM python:3.13-slim AS app

RUN useradd --create-home sitetwin
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY sitetwin ./sitetwin
COPY app ./app

USER sitetwin
EXPOSE 8501
CMD ["streamlit", "run", "app/main.py", "--server.address=0.0.0.0", "--server.headless=true"]

FROM app AS etl

USER root
COPY requirements-geo.txt .
RUN pip install --no-cache-dir -r requirements-geo.txt
USER sitetwin
CMD ["python", "-m", "sitetwin.etl"]
