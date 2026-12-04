# syntax=docker/dockerfile:1.7
# This image wraps the released Linux x64 binary. Build with --platform=linux/amd64.
FROM scratch
ADD --checksum=sha256:d4be64262405ee9d68ecabb6b7036fee6c3a66e73a399475253311d4bbe61738 --chmod=0555 https://github.com/h0lang/h0-mcp/releases/download/v0.1.5/h0-mcp-linux-x64 /h0-mcp
COPY --chmod=0444 LICENSE /LICENSE
LABEL org.opencontainers.image.source="https://github.com/h0lang/h0-mcp" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="0.1.5" \
      io.modelcontextprotocol.server.name="io.github.h0lang/h0-mcp"
USER 65532:65532
ENTRYPOINT ["/h0-mcp"]
