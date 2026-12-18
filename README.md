# MarineWorkbench R03

Offline documentary review tools for geometry, inventory, source custody and runner evidence. This repository starts a new implementation history. It does not establish the ancestry of the historical engineering checkpoint. All engineering and execution holds remain in effect.

## Run the public synthetic demo

Use Python 3.12 from the repository root. No network, solver, credentials or connected services are needed.

```sh
python -B -m unittest -v tests.original_inventory tests.test_r03
mkdir returns
python -B workbench.py review returns demo.zip
python -B workbench.py review returns repeat.zip --replay demo.zip
cmp demo.zip repeat.zip
```

The two review commands deliberately exit 3 for a held result. Exit 2 signals rejected input or execution failure. Use new output paths. Extract the ZIP and open Review.html locally. The receipt contains checksums, the intake state and explicit holds. The synthetic mode shows four cases with 21 open paths each. It rejects owner forms. Private input bytes, filled forms, physical geometry and operational records stay outside the public repository.

## Geometry policy

The checker compares known parts of every receiving frame, including partially filled cases. It checks the declared frame ID, axes, datum, metre units and the file digest, source revision and object locator for both the receiving geometry and signed declaration. A local file alias can change without changing the referenced record. A known disagreement rejects the packet and suppresses all subtotals. Unknowns stay incomplete. Frame keys outside the documented schema require manual review. Frame comparison does not authenticate a signature, prove physical equivalence or certify CAD.

The regression oracle in tests/geometry_review.py independently compares all case pairs over 12 synthetic scenarios and 24 permutations. It requires the pinned R02 archive as a separate local input. Run it only in the authorized isolated workspace.

## Evidence interfaces

- `workbench.py source ROLE FILE SHA256` checks one returned artifact. Roles are workshop, handoff, revision_manifest and signoff.
- `workbench.py sources DIRECTORY INDEX SHA256` compares four artifacts against an independently pinned review index. The index is a local wrapper. The original external records must be reviewed separately. See review_records.py and tests/test_r03.py for the concrete formats.
- `custody.py SNAPSHOT BUNDLE SHA256 FREEZE_REF` checks a self-contained Git bundle in an empty bare repository. Use an approved offline environment with bounded resources and a Git version supporting --no-lazy-fetch. This command returns 0 only for byte correspondence, 2 otherwise. Annotated tags, distinct branches, export filters, additional paths and authenticity need separate review.
- Optional CI.json and OCI.json in the returns directory describe separate job observations. The tests show their expected fields. The checker compares declarations, verifies local log hashes and reports inconsistencies per lane. It does not run jobs, infer capability from HTTP or browser checks, or qualify either runner. A missing or inconsistent record stays held.
- Separate pinned private inputs enable the internal dashboard and optional PDF field-presence checks with pypdf. Do not put real returns in the public checkout. Missing private inputs select an explicitly synthetic profile.

Use trusted, immutable local directories and an isolated, resource-limited environment when reviewing incoming archives. Receipts can contain project metadata. Keep originals and a trusted copy of each digest separately. A digest is no substitute for reviewer approval. No command clears QA-104, G0, pilot holds, physical M130 or VP1304.
