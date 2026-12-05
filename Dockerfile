# syntax=docker/dockerfile:1.7
# This image wraps the released Linux x64 binary. Build with --platform=linux/amd64.
FROM scratch
ADD --checksum=sha256:3e52fae6a8dfedd40a147a51f1a05da75b9b73ee547df1e7d9f677f14c9beff4 --chmod=0555 https://github.com/h0lang/h0-mcp/releases/download/v0.1.6/h0-mcp-linux-x64 /h0-mcp
COPY --chmod=0444 LICENSE /LICENSE
LABEL org.opencontainers.image.source="https://github.com/h0lang/h0-mcp" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="0.1.6" \
      io.modelcontextprotocol.server.name="io.github.h0lang/h0-mcp"
USER 65532:65532
ENTRYPOINT ["/h0-mcp"]
