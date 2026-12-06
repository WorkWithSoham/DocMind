# syntax=docker/dockerfile:1
# api-service runtime image. Build from the repo root:
#   docker build -f api-service/Dockerfile .
#
# Multi-stage: the JDK and Maven exist only in the build stage; the final image is a JRE
# plus one jar, so it is smaller and has fewer tools for an attacker to use.

FROM eclipse-temurin:21-jdk AS build
WORKDIR /build
# Dependencies first, as their own layer: editing code then rebuilds in seconds instead of
# re-downloading every jar. The cache mount keeps ~/.m2 between builds.
COPY api-service/.mvn .mvn
COPY api-service/mvnw api-service/pom.xml ./
RUN --mount=type=cache,target=/root/.m2 ./mvnw -q -B dependency:go-offline
COPY api-service/src src
# Tests run in CI and in the dev container (they need Docker for Testcontainers), not here.
RUN --mount=type=cache,target=/root/.m2 ./mvnw -q -B package -DskipTests \
    && cp target/api-service-*.jar app.jar

FROM eclipse-temurin:21-jre
# Non-root. uid 1000 (the image's existing "ubuntu" user) on purpose: every DocMind
# container and the dev container share uid 1000, so all of them can read and write the
# shared docmind-files volume. A new, empty volume copies this directory's ownership.
RUN mkdir -p /data/files && chown 1000:1000 /data/files
WORKDIR /app
COPY --from=build /build/app.jar app.jar
USER 1000:1000
EXPOSE 8080
# Size the heap from the container's memory limit, not the host's RAM.
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "-jar", "app.jar"]
