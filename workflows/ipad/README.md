# ipad (workflow ipad of alta-system/workflows)

PDFs to the owner's iPad through iCloud Drive and Apple Pencil annotations pulled back: `ipad-deliver`, the iPad
backend of the `deliver` contract v1. The contract itself is `DELIVER.md`; `tests/test_deliver_contract.py` tests
every backend it finds: this one, `rm-deliver` of the remarkable package clone (`$ALTA_PACKAGES`, default
`~/alta_system/alta-system/packages/remarkable`) and the briefing workflow's render hook (`../briefing`).
Was the package `alta-system/packages/ipad` v0.1.0 (archived 2026-11-28, R-058: Alta glue is a workflow).

    scripts/install.sh [--dry-run]
    scripts/check.sh
    zsh tests/selftest.sh

Unverified: the Files Markup round trip on a real iPad, and a Gateway-scheduled run writing to iCloud Drive (TCC).
