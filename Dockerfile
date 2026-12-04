# syntax=docker/dockerfile:1.7
# This image wraps the released Linux x64 binary. Build with --platform=linux/amd64.
FROM scratch
ADD --checksum=sha256:db40531faeb5734acabf934ed0d199c320b4c1404f84e778a81a9a93a08fa6db --chmod=0555 https://github.com/h0lang/h0-mcp/releases/download/v0.1.3/h0-mcp-linux-x64 /h0-mcp
COPY --chmod=0444 LICENSE /LICENSE
LABEL org.opencontainers.image.source="https://github.com/h0lang/h0-mcp" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="0.1.3" \
      io.modelcontextprotocol.server.name="io.github.h0lang/h0-mcp"
USER 65532:65532
ENTRYPOINT ["/h0-mcp"]
