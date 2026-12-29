FROM eclipse-temurin:21-jdk-noble@sha256:94b1944cddd1829ecf6adec6f7b0dd9eb8727320d91309cf053ee9429baf5630 AS tools
RUN apt-get update && apt-get install -y --no-install-recommends unzip && rm -rf /var/lib/apt/lists/*
ENV ANDROID_HOME=/opt/android
RUN curl -fsSLo /tmp/gradle.zip https://services.gradle.org/distributions/gradle-9.9.4-bin.zip \
  && echo "b2e9488498a2495d12f499d55c9a16fc48b1961ef051d384e13276e333de9f9b  /tmp/gradle.zip" | sha256sum -c \
  && unzip -q /tmp/gradle.zip -d /opt && rm /tmp/gradle.zip \
  && curl -fsSLo /tmp/sdk.zip https://dl.google.com/android/repository/commandlinetools-linux-17093898_latest.zip \
  && unzip -q /tmp/sdk.zip -d /tmp/sdk && mkdir -p $ANDROID_HOME/cmdline-tools \
  && mv /tmp/sdk/cmdline-tools $ANDROID_HOME/cmdline-tools/latest && rm -rf /tmp/sdk /tmp/sdk.zip \
  && yes | $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager --licenses > /dev/null \
  && $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager --install "platforms;android-37.0" > /dev/null
ENV PATH=/opt/gradle-9.9.4/bin:$PATH

FROM tools AS build
WORKDIR /app
COPY . .
RUN --mount=type=cache,target=/root/.gradle gradle --no-daemon --console=plain testDebugUnitTest lintDebug assembleDebug

FROM scratch
COPY --from=build /app/app/build/outputs/apk/debug/app-debug.apk /
