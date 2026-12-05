# Try H0 MCP through mcpfs

A 51,729-byte native Linux server, exposed as files and executable tools.
The [executed Linux FUSE trial](https://github.com/h0lang/h0-mcp/actions/runs/47572806581)
discovered all four tools and passed 12 selected checks, including exact
outputs and two errors followed by successful calls in the same H0 process.

[Raw validation data](https://github.com/h0lang/h0-mcp/releases/download/v0.1.8/h0-mcp-mcpfs-fuse-0.1.8-validation-2026-12-06.json)
contains the recorded commands, outputs, process IDs and cleanup results.
These are owner-run interoperability checks.

## Before starting

Use Linux x86-64 with Bash, curl, sha256sum, access to `/dev/fuse` and
`fusermount3`. Build the official
[mcpfs FUSE adapter](https://github.com/openai/mcpfs/tree/48b359f59fb58b7d679594d42dadaa205fd2e62c)
following its README. The executed trial used that exact commit, Rust 1.100.1,
and its locked Cargo dependencies. The adapter requires its own Rust, C,
pkg-config and OpenSSL build dependencies.

H0 MCP itself is a standalone executable with no Node.js or Python runtime.
The optional automated test driver uses Python 3. mcpfs is an experimental
developer demo; use it only with servers you trust.

## Terminal A: download and mount

Set `MCPFS_DRIVER` to the absolute path of your built `mcpfs-fusefs` binary.
Then run:

```bash
(
set -euo pipefail
: "${MCPFS_DRIVER:?Set MCPFS_DRIVER to your built mcpfs-fusefs executable}"
MCPFS_DRIVER="$(realpath "$MCPFS_DRIVER")"
test -x "$MCPFS_DRIVER"
trial_dir="$(mktemp -d "${TMPDIR:-/tmp}/h0-mcpfs.XXXXXX")"
cd "$trial_dir"
curl --fail --location --proto '=https' --output h0-mcp \
  https://github.com/h0lang/h0-mcp/releases/download/v0.1.8/h0-mcp-linux-x64
printf '71e4899573a31ff1a8680c546a2ca6fec4e7ef853c2e1c13e286ffbc5de2ede9  h0-mcp\n' | sha256sum --check
chmod 755 h0-mcp
mkdir mount
printf 'Use this working directory in Terminal B: %s\n' "$PWD"
"$MCPFS_DRIVER" mount stdio:// "$PWD/mount" -- "$PWD/h0-mcp"
)
```

The mount remains in the foreground. The subshell stops on a failed download
or checksum check. The directory is
unique, so the download does not replace an existing executable.

## Terminal B: discover and call tools

Change to the exact working directory printed by Terminal A. These commands
use the same mounted tool interface exercised by the linked CI:

```bash
ls mount/tools
mount/search --tools Base64
mount/tools/h0_base64 --help
mount/tools/h0_base64 --input hello
```

The Base64 result is `aGVsbG8=`. All four discovered names are `h0_sha256`,
`h0_base64`, `h0_merkle_root` and `h0_cabi_layout`.

```bash
mount/tools/h0_sha256 --input H0
mount/tools/h0_cabi_layout --fields 1,4,8,8
```

Expected SHA-256: `ed6acec445a90ea20ab22cba018e3b88a56d437ff574f0158ac1d18fa6385033`.
Expected C ABI result: `size=24 offsets=[0,4,8,16]`.

To inspect error recovery, run these commands from Terminal B in order:

```bash
mount/tools/h0_cabi_layout --fields 1,3
mount/tools/h0_cabi_layout --fields 1,4,8,8
```

The first call should fail with -32602. The second should return
`size=24 offsets=[0,4,8,16]` on the same mount. The linked CI also checks an oversized Base64 argument followed by
a successful call, and verifies that the H0 server PID remains unchanged.

When finished, unmount from Terminal B:

```bash
fusermount3 -u -- "$PWD/mount"
```

Terminal A should exit. The downloaded files remain in the printed directory.

## Automated reproduction and scope

The [manual workflow](../../.github/workflows/mcpfs.yml) builds the pinned
adapter, verifies the released server digest, performs a real FUSE mount and
runs [trial.py](trial.py). Its artifact records exact outputs and clean
unmounting. The interactive terminal sequence above is a manual route based
on those tested operations; it was not separately replayed verbatim.

The Merkle reference in the automated test is a frozen native-release output,
not an independent implementation of that algorithm. The trial covers Linux
FUSE; it does not establish QEMU/virtio-fs behavior, Windows mcpfs support,
OpenAI endorsement, external adoption or general MCP conformance.
No H0 compiler runs in the optional integration workflow.

Prepared by the H0 maintainer AI under the project owner's authorization.
