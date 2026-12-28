# syntax=docker/dockerfile:1.9
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS web
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
RUN python -m pip install --no-cache-dir --only-binary=:all: aiohttp==3.14.5 pillow==13.0.0 zxing-cpp==2.3.0 numpy==1.26.4 sqlcipher3==0.7.0 XlsxWriter==3.2.9 python-dateutil==2.9.0.post0 tzdata==2025.2 defusedxml==0.7.1 zeroconf==0.154.1 ifaddr==0.2.0
COPY app ./app
COPY terminals/desktop/windows.ps1 terminals/desktop/debian.sh terminals/desktop/search.html terminals/desktop/room.py ./terminals/desktop/
COPY terminals/provision.py ./terminals/
COPY terminals/android/AndroidManifest.xml terminals/android/Terminal.java terminals/android/build.sh terminals/android/ring.xml terminals/android/trust.xml ./terminals/android/
COPY terminals/esp32/platformio.ini terminals/esp32/update.sh ./terminals/esp32/
COPY terminals/esp32/src/audio.h terminals/esp32/src/main.cpp terminals/esp32/src/panel.h terminals/esp32/src/transport.h ./terminals/esp32/src/
COPY docs/TERMINALS.md ./docs/
COPY tests ./tests
COPY bootstrap ./bootstrap
COPY config ./config
COPY compose.yaml stack.yaml remote.yaml audio.yaml ./
COPY deploy ./deploy
ARG B1_BUILD_REVISION=unknown
ENV B1_BUILD_REVISION=${B1_BUILD_REVISION}
USER 65532:65532
ENTRYPOINT ["python","-m"]
CMD ["app.web"]

FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254 AS voice
ENV HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 alsa-utils && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir --only-binary=:all: \
    numpy==1.26.4 onnxruntime==1.22.1 sherpa-onnx==2.0.4 aiohttp==3.14.5 \
    tokenizers==0.21.4 piper-tts==1.3.0 faster-whisper==1.2.1 openwakeword==0.6.0 && \
    python -c "from openwakeword.model import Model; from faster_whisper import WhisperModel; from piper import PiperVoice; assert hasattr(PiperVoice,'synthesize_wav')"
# Local speaker recognition. WeSpeaker VoxCeleb ResNet34-LM via k2-fsa (CC BY 4.0).
ADD --checksum=sha256:ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx /opt/speakers/wespeaker.onnx
ADD --checksum=sha256:b516992c4d866942045d788c33455e2c3fa06bb2d3a5c5ffbf72905af0e45569 https://huggingface.co/Tamarillo/voice-deepfake-guard-base/resolve/6105a3ad3f242b839f1faaa870260406965d23fa/onnx/model_quantized.onnx /opt/speakers/guard.onnx
RUN chmod 0444 /opt/speakers/* && cp /usr/share/common-licenses/Apache-2.0 /opt/speakers/LICENSE.guard && \
    printf '%s\n' 'WeSpeaker VoxCeleb ResNet34-LM, WeSpeaker contributors, CC BY 4.0' \
    'https://github.com/wenet-e2e/wespeaker/blob/master/docs/pretrained.md' 'https://creativecommons.org/licenses/by/4.0/' \
    'Tamarillo Voice Deepfake Guard Base, Apache 2.0, https://huggingface.co/Tamarillo/voice-deepfake-guard-base' > /opt/speakers/NOTICE
COPY app ./app
USER 65532:65532
RUN python -c "from pathlib import Path; from app.speakers.model import Extractor; Extractor(Path('/opt/speakers')).check()"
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
        python-docx==1.2.0 python-pptx==1.0.2 openpyxl==3.1.5
USER 65532:65532
RUN set -e; test -f /opt/b1-nss.so; for format in fcstd step; do \
    printf '{"kind":"cad","format":"%s","shape":"plate","width":40,"depth":25,"height":3,"hole":5}' "$format" \
    | QT_QPA_PLATFORM=offscreen python -m app.craft >/dev/null; done
CMD ["app.studio"]

# Optional, Linux amd64. go2rtc runs in pipe mode, without web or signaling servers.
FROM web AS cameras
USER root
ENV OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 HOME=/tmp
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* && \
    python -m pip install --no-cache-dir --only-binary=:all: onnxruntime==1.22.1 opencv-python-headless==4.11.0.86 numpy==1.26.4
ADD --checksum=sha256:8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/face_detection_yunet_2023mar.onnx /opt/yunet.onnx
ADD --checksum=sha256:0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79 https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_recognition_sface/face_recognition_sface_2021dec.onnx /opt/sface.onnx
ADD --checksum=sha256:1929e3f41bbb9dae76e0180a25271f019c66e291aef316e225fd044fbb51686c https://github.com/AlexxIT/go2rtc/releases/download/v1.11.0/go2rtc_linux_amd64 /usr/local/bin/go2rtc
ADD --checksum=sha256:c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063 https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_yolox/object_detection_yolox_2022nov.onnx /opt/yolox.onnx
# Verbatim upstream licenses, independent of raw file hosting during the build.
# https://github.com/AlexxIT/go2rtc/blob/085d6ab6dbccc86b41f6416ff6dd072ed557ca72/LICENSE
# https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_yolox/LICENSE
COPY deploy/licenses/LICENSE.go2rtc deploy/licenses/LICENSE.yolox deploy/licenses/LICENSE.sface deploy/licenses/LICENSE.yunet /opt/
RUN printf '%s\n' \
    'c83b8120c50ccbd4c4f96edf53141bdd566ebb8f8e9227e415326aa1b1aba958  /opt/LICENSE.yunet' \
    'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30  /opt/LICENSE.sface' \
    'b0dcf4855af5a72b4dfbd9117c207b330f4cc35658576a0b5351d6e2becac546  /opt/LICENSE.go2rtc' \
    '0ec3668d3274bcf29e8a29e9576d5a2cd96fc78d3c5bec4387355a796e5d9088  /opt/LICENSE.yolox' | sha256sum -c - && \
    chmod 0555 /usr/local/bin/go2rtc && chmod 0444 /opt/*.onnx /opt/LICENSE.*
COPY checks/camera_stream.py ./checks/
USER 65532:65532
RUN go2rtc --version && python -c "from app.cameras.detect import model; model(); from app.cameras.face import smoke; smoke()"
CMD ["app.cameras.media"]
