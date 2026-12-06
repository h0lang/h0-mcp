# syntax=docker/dockerfile:1.7
# This image wraps the released Linux x64 binary. Build with --platform=linux/amd64.
FROM scratch
ADD --checksum=sha256:ccda9deebde49467242b9c8b5a4ba4dc5322d0867ffe05566dcb0262711ad8df --chmod=0555 https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-linux-x64 /h0-mcp
COPY --chmod=0444 LICENSE /LICENSE
LABEL org.opencontainers.image.source="https://github.com/h0lang/h0-mcp" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="0.1.11" \
      io.modelcontextprotocol.server.name="io.github.h0lang/h0-mcp"
USER 65532:65532
ENTRYPOINT ["/h0-mcp"]
