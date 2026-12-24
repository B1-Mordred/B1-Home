FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS web
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
RUN python -m pip install --no-cache-dir --only-binary=:all: aiohttp==3.14.5 pillow==13.0.0 numpy==1.26.4 sqlcipher3==0.7.0 XlsxWriter==3.2.9 python-dateutil==2.9.0.post0 tzdata==2025.2
COPY app ./app
COPY tests ./tests
COPY bootstrap ./bootstrap
COPY config ./config
COPY compose.yaml stack.yaml remote.yaml audio.yaml ./
COPY deploy ./deploy
USER 65532:65532
ENTRYPOINT ["python","-m"]
CMD ["app.web"]

FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254 AS voice
ENV HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 alsa-utils && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir --only-binary=:all: \
    numpy==1.26.4 onnxruntime==1.22.1 aiohttp==3.14.5 \
    tokenizers==0.21.4 piper-tts==1.3.0 faster-whisper==1.2.1 openwakeword==0.6.0 && \
    python -c "from openwakeword.model import Model; from faster_whisper import WhisperModel; from piper import PiperVoice; assert hasattr(PiperVoice,'synthesize_wav')"
COPY app ./app
USER 65532:65532
ENTRYPOINT ["python","-m"]
CMD ["app.voice"]

FROM web AS studio
USER root
ENV HOME=/tmp LANG=C.UTF-8
RUN apt-get update && apt-get install -y --no-install-recommends \
    xvfb xauth xdotool scrot python3-tk libseccomp2 git openscad freecad-python3 python3-numpy libnss-wrapper libreoffice-writer libreoffice-calc libreoffice-impress \
    chromium fonts-liberation poppler-utils tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng pandoc && \
    ln -s "$(find /usr/lib -name libnss_wrapper.so -print -quit)" /opt/b1-nss.so && \
    rm -rf /var/lib/apt/lists/* && python -m pip install --no-cache-dir playwright==1.56.0 \
        python-docx==1.2.0 python-pptx==1.0.2 openpyxl==3.1.5 defusedxml==0.7.1
USER 65532:65532
RUN set -e; test -f /opt/b1-nss.so; for format in fcstd step; do \
    printf '{"kind":"cad","format":"%s","shape":"plate","width":40,"depth":25,"height":3,"hole":5}' "$format" \
    | QT_QPA_PLATFORM=offscreen python -m app.craft >/dev/null; done
CMD ["app.studio"]
