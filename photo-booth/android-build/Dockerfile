# The toolchain photo-booth's APKs are built with, so nothing Android goes on
# the host: JDK 21, Node 22 (Gradle runs Expo's autolinking and Metro's bundler),
# and the Android SDK at the versions React Native 0.88 (Expo SDK 58) asks for
# — see node_modules/react-native/gradle/libs.versions.toml and reanimated's
# cmakeVersion. Gradle may still fetch a missing SDK part itself: the SDK is
# owned by the build user and its licenses are accepted.
#
# Used by photo-booth/scripts/build-apk.sh, which runs it as the host user
# (UID/GID build args) with the repo mounted at /work.
FROM node:22-bookworm-slim AS node

FROM eclipse-temurin:21-jdk-noble

ARG UID=1000
ARG GID=1000
ARG CMDLINE_TOOLS=17093898
ARG CMDLINE_TOOLS_SHA1=004febf4fc1c08a429c3a8bb9811ce5b48c69652
# compileSdk 37: the SDK names that platform android-37.0.
ARG PLATFORM=android-37.0
ARG BUILD_TOOLS=37.0.0
ARG NDK=27.1.12297006
ARG CMAKE=3.30.5

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl unzip git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && node --version

# The host user, so files written into the bind-mounted repo stay theirs. The
# image's ubuntu user may already hold the UID; reuse it under a new name.
RUN if getent passwd "$UID" >/dev/null; then \
        usermod -l builder -d /home/builder -m "$(getent passwd "$UID" | cut -d: -f1)"; \
    else \
        groupadd -g "$GID" builder 2>/dev/null || true; \
        useradd -m -u "$UID" -g "$GID" builder; \
    fi \
    && mkdir -p /home/builder/.gradle && chown -R "$UID:$GID" /home/builder

ENV ANDROID_HOME=/opt/android-sdk
ENV ANDROID_SDK_ROOT=/opt/android-sdk
ENV PATH=$PATH:/opt/android-sdk/cmdline-tools/latest/bin:/opt/android-sdk/platform-tools

RUN mkdir -p /opt/android-sdk/cmdline-tools \
    && curl -fsSL -o /tmp/tools.zip "https://dl.google.com/android/repository/commandlinetools-linux-${CMDLINE_TOOLS}_latest.zip" \
    && echo "${CMDLINE_TOOLS_SHA1}  /tmp/tools.zip" | sha1sum -c - \
    && unzip -q /tmp/tools.zip -d /opt/android-sdk/cmdline-tools \
    && mv /opt/android-sdk/cmdline-tools/cmdline-tools /opt/android-sdk/cmdline-tools/latest \
    && rm /tmp/tools.zip \
    && yes | sdkmanager --licenses >/dev/null \
    && sdkmanager --install "platform-tools" "platforms;${PLATFORM}" "build-tools;${BUILD_TOOLS}" "ndk;${NDK}" "cmake;${CMAKE}" \
    # sdkmanager exits 0 even when it can't find a package: check each one landed.
    && for d in platform-tools "platforms/${PLATFORM}" "build-tools/${BUILD_TOOLS}" "ndk/${NDK}" "cmake/${CMAKE}"; do \
        test -d "/opt/android-sdk/$d" || { echo "missing SDK part: $d" >&2; exit 1; }; \
    done \
    && chown -R "$UID:$GID" /opt/android-sdk

USER builder
WORKDIR /work/photo-booth
# Gradle's cache (a named volume in build-apk.sh, so it outlives the container).
ENV GRADLE_USER_HOME=/home/builder/.gradle
