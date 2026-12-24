# hf-blender runtime: Blender LTS + ffmpeg + python libs, for Hugging Face Jobs (NVIDIA GPU or CPU).
FROM debian:trixie-slim AS blender
ARG BLENDER_VERSION=5.2.6
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl xz-utils
RUN set -eu; s="${BLENDER_VERSION%.*}"; f="blender-${BLENDER_VERSION}-linux-x64.tar.xz"; cd /tmp; \
    for m in https://download.blender.org https://mirrors.ocf.berkeley.edu/blender https://ftp.nluug.nl/pub/graphics/blender; do \
      curl -fL --retry 2 -o "$f" "$m/release/Blender$s/$f" && \
      curl -fsL "$m/release/Blender$s/blender-${BLENDER_VERSION}.sha256" | grep " $f\$" | sha256sum -c - && break || rm -f "$f"; \
    done; \
    mkdir /opt/blender; tar -xJf "$f" -C /opt/blender --strip-components=1; \
    # AMD (HIP) GPU kernels are only opened on AMD hardware, which HF Jobs does not have
    rm -rf /opt/blender/$s/scripts/addons_core/cycles/lib/*.fatbin* /opt/blender/$s/scripts/addons_core/cycles/lib/*.hipfb*; \
    # CUDA kernels of cards older than T4 (sm_75), static libs, UI translations: 270 MB nobody loads here
    rm -f /opt/blender/$s/scripts/addons_core/cycles/lib/kernel_sm_[3-6]*.cubin* /opt/blender/$s/scripts/addons_core/cycles/lib/kernel_sm_70.cubin*; \
    find /opt/blender/$s/datafiles/locale -mindepth 1 -maxdepth 1 -type d -exec rm -rf {} +; find /opt/blender -name '*.a' -delete; \
    ln -s "$s" /opt/blender/current; \
    # two OFL display faces Debian does not package
    mkdir /opt/fonts; for u in dmserifdisplay/DMSerifDisplay-Regular.ttf anton/Anton-Regular.ttf; do \
      curl -fsSL --retry 3 -o "/opt/fonts/${u#*/}" "https://raw.githubusercontent.com/google/fonts/main/ofl/$u"; done; \
    # libraries for scripts AND standalone tools: one python for everything
    /opt/blender/current/python/bin/python3.* -m ensurepip; \
    /opt/blender/current/python/bin/python3.* -m pip install --no-cache-dir --no-compile pillow opencv-python-headless scipy soundfile huggingface_hub

FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl procps ffmpeg \
      libx11-6 libxrender1 libxxf86vm1 libxfixes3 libxi6 libxkbcommon0 libsm6 libice6 libxext6 libxrandr2 libxinerama1 libxcursor1 libwayland-client0 libdecor-0-0 \
      libgl1 libegl1 libgles2 libopengl0 libglx-mesa0 libegl-mesa0 libgl1-mesa-dri libgbm1 libvulkan1 mesa-vulkan-drivers vulkan-tools mesa-utils-bin \
      xvfb xauth \
      fonts-inter fonts-montserrat fonts-bebas-neue fonts-jetbrains-mono fonts-lato fontconfig \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc/* /usr/share/man/* \
    # of Mesa's Vulkan drivers keep only the software one (lavapipe)
    && find /usr/share/vulkan/icd.d -name '*.json' ! -name 'lvp*' -delete \
    && find /usr/lib/x86_64-linux-gnu -maxdepth 1 -name 'libvulkan_*.so' ! -name 'libvulkan_lvp.so' -delete
COPY --from=blender /opt/fonts /usr/share/fonts/truetype/hf-blender
COPY --from=blender /opt/blender /opt/blender
RUN ln -s /opt/blender/blender /usr/local/bin/blender \
    && for n in python python3; do ln -s "$(ls /opt/blender/current/python/bin/python3.* | head -1)" /usr/local/bin/$n; done \
    && blender --version && python3 -c "import numpy, PIL, cv2, scipy, soundfile, huggingface_hub" \
    && ffmpeg -hide_banner -encoders | grep -E 'libx264|libx265'
# Shader and kernel caches of every HF GPU (EEVEE first frame 21 s -> 4 s on T4) and Cycles CUDA kernels for A100/H200
# (first frame 4+ min -> seconds). Made by runtime/bench/merge_cache.py.
ARG WARM_CACHE=https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/runtime/warm-cache-5.2.6-1.tar.gz
ARG WARM_CACHE_SHA256=351e891eea6780875f9fb8c223b1bca948a732dde4188328f0c4f87b0d79297d
RUN curl -fsSL --retry 3 -o /tmp/c.tar.gz "$WARM_CACHE" && echo "$WARM_CACHE_SHA256  /tmp/c.tar.gz" | sha256sum -c - \
    && tar -xzf /tmp/c.tar.gz -C / --no-same-owner && rm /tmp/c.tar.gz
# HF Jobs always inject NVIDIA's graphics libraries; other hosts need the capabilities variable
ENV NVIDIA_DRIVER_CAPABILITIES=all PYTHONUNBUFFERED=1
CMD ["blender", "--version"]
