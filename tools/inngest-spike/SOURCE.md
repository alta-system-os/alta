# Third-party sources of the inngest-spike tool

| what | version | source | licence | how it is used |
|---|---|---|---|---|
| Inngest CLI / server (`inngest start`) | 1.53.0 (build d7720d230), released 2026-11-12 | https://github.com/inngest/inngest/releases/tag/v1.53.0, `inngest_1.53.0_darwin_{arm64,amd64}.tar.gz` | SSPL-1.0 with a Delayed Open Source Publication (DOSP) clause: each release becomes Apache-2.0 three years after it is published (`LICENSE.md` in the tarball, copied next to the binary as `LICENSE-inngest.md`) | downloaded by `scripts/install.sh --apply`, never vendored in this repo; run unmodified, self-hosted, for the owner only (no service offered to third parties) |
| `inngest` TypeScript SDK (npm) | 4.27.0 | https://www.npmjs.com/package/inngest, https://github.com/inngest/inngest-js | Apache-2.0 | worker dependency, locked in `worker/package-lock.json`, installed with `npm ci --ignore-scripts` |

## Pinned checksums (sha256 of the release tarballs, from the release's `checksums.txt`, checked by install.sh)

- darwin_arm64: `41a8410a936680ebee520ec0a6cc4c98f8a8da9f2410feaba73d75c8b6c78871`
- darwin_amd64: `06cdb4e98fe0e419ea2a8f1aa76d93ebe6090a138f580a1ab142d45a77285224`

## Local changes to the binary

None to its code. After the checksum, install.sh re-signs the binary **ad hoc** (`codesign -s - -f`), which drops
Apple's hardened runtime so `shim/loopback-bind.dylib` can be injected (DYLD_INSERT_LIBRARIES). Reason: in 1.53.0
`--host` only applies to the HTTP API (8288); the connect gateway (8289) and the two internal gRPC servers
(50052, 50053) bind the wildcard address and no flag changes that (`--connect-*-grpc-ip` only sets the address
advertised to peers). Observed on 2026-12-02 with `lsof`: `*:8289`, `*:50052`, `*:50053`; with the shim, all
four on 127.0.0.1. A macOS sandbox profile (`sandbox-exec`, deny network-bind) did not stop the wildcard binds.
Upstream fix to ask for: a bind-host flag for the connect gateway and gRPC servers.
