# syntax=docker/dockerfile:1.7
# This image wraps the released Linux x64 binary. Build with --platform=linux/amd64.
FROM scratch
ADD --checksum=sha256:71e4899573a31ff1a8680c546a2ca6fec4e7ef853c2e1c13e286ffbc5de2ede9 --chmod=0555 https://github.com/h0lang/h0-mcp/releases/download/v0.1.8/h0-mcp-linux-x64 /h0-mcp
COPY --chmod=0444 LICENSE /LICENSE
LABEL org.opencontainers.image.source="https://github.com/h0lang/h0-mcp" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="0.1.8" \
      io.modelcontextprotocol.server.name="io.github.h0lang/h0-mcp"
USER 65532:65532
ENTRYPOINT ["/h0-mcp"]
