FROM --platform=linux/amd64 golang:1.24.4-bookworm@sha256:57c2a5d8fa190d48c3ab19374eee0df78766263072c99c8d569c909335212f44 AS engine
WORKDIR /build
COPY engine ./engine
RUN ./engine/build.sh install-dependencies
COPY go.mod go.sum ./
COPY src/server ./src/server
RUN ./engine/build.sh compile

FROM scratch
COPY --from=engine /out/ /
