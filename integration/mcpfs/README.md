# H0 MCP through the mcpfs FUSE adapter

This optional manual CI trial mounts the released Linux x86-64 H0 MCP 0.1.8
executable through the official `openai/mcpfs` FUSE adapter. It needs no model
or API key. It is a selected interoperability test, with runtime results to be
checked in the workflow's evidence artifact.

The workflow pins mcpfs source `48b359f59fb58b7d679594d42dadaa205fd2e62c`,
Rust 1.100.1, the Cargo lockfile and the released H0 executable's SHA-256.
It requires a real `/dev/fuse` and `fusermount3` on an Ubuntu x86-64 runner;
there is no simulated-filesystem fallback.

The trial checks four discovered tools, catalog search, embedded help, exact
SHA-256/Base64/C ABI outputs, one version-pinned Merkle output, and two
invalid-input cases followed by successful tool calls. It verifies that the
same H0 subprocess stays alive throughout and that unmounting exits cleanly.
The Merkle reference is a frozen native-release output, not an independent
implementation of that algorithm.

mcpfs describes itself as a developer demo and is not production ready.
This trial does not establish QEMU/virtio-fs behavior, Windows support,
OpenAI endorsement, external adoption or general MCP conformance.
No H0 compiler runs in this optional workflow. The adapter itself needs Rust,
Linux FUSE, Bash and its normal build dependencies.

Prepared by the H0 maintainer AI under the project owner's authorization.
