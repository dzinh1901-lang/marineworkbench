# MarineWorkbench R06

Offline documentary review tools for geometry, inventory, source custody and runner evidence. This repository starts a new implementation history. It does not establish the ancestry of the historical engineering checkpoint. All engineering and execution holds remain in effect.

## Run the public synthetic demo

Use Python 3.12 from the repository root. No network, solver, credentials or connected services are needed.

```sh
python -B -m unittest -v tests.original_inventory tests.test_r03 tests.test_r04 tests.test_r05 tests.test_r06 tests.test_conflicts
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

## Synthetic hydrostatics and signed load transfer

```sh
python -B workbench.py reference control.zip
python -B workbench.py reference second.zip --replay control.zip
cmp control.zip second.zip
```

Both commands return 3 on successful verification with holds. Open Reference.html inside the extracted archive. The CSV uses decimal SI values. In reference.json exact fractions are strings. Distances are in metres, areas in square metres, volumes in cubic metres, mass in kg and forces in N unless the key states otherwise.

The centred four-metre fixture has width 2 + z at height z in [0, 2]. At each quarter-metre draft d, compare polygon moments against integrals of width and height times width. The waterplane equals the derivative of volume. Pressure on the two ends has zero vertical component. Sum the bottom and sloping side contributions and compare with the weight of displaced fluid. Each row is a separate balance with its own supported mass. Wetted area includes both ends and excludes the waterplane. Only the wetted-area comparison needs floating arithmetic (absolute tolerance 1e-8, relative 1e-12).

The right-handed load fixture maps source coordinates into target axes with +X forward, +Y port and +Z up. Rotate force and free couple, convert the translated point from mm to m once and add the arm cross force at the target origin. Tests cover reflections, reverse transport and unit scale. The checks establish analytic consistency only. No CFD, trim, stability, vessel operation or release is inferred.

Intake schema 6 records inventory status separately. A rejected CI or OCI record rejects the overall packet with exit 2 while retaining the other lane for inspection. Timestamps must declare UTC. Use the original version to replay older receipts.

## Offline history receipt

Use Git with SHA-1 support in a disposable isolated workspace. Obtain the controlling ref and both SHA-256 digests independently. Keep the complete bundle and the original object-request TSV outside the checkout.

```sh
python -B workbench.py snapshot "$archive"
python -B workbench.py history "$bundle" "$bundle_sha256" "$ref" "$tsv" "$tsv_sha256" "$archive" > history-receipt.json
```

The command imports objects into an empty temporary bare repository, verifies the object graph and requires every requested commit including the frozen checkpoint to be reachable from the named tip. It reports held and candidate file comparisons separately. False means different bytes and null means no comparator. Review all differences, request coverage, signatures, separate successor delivery and source authority independently. Exit 3 means review required even if hashes match. Exit 2 rejects invalid evidence. No remote connection or source execution is needed. The bundle tests construct disposable synthetic histories using local Git.

R05 pins the original export and six-revision TSV independently of supplied hashes. Snapshot review checks all 4,035 listed members. It derives Git identities for 4,012 paths outside source/.local/ and reports 18 local exclusions. The history command requires all five earlier objects to be ancestors of the checkpoint. The checkpoint must be reachable from the supplied ref. Missing, changed or linked export files and held comparator mismatches reject the result. Additional repository paths are counted for manual review. This is a subset check and does not prove complete tree equality, mode equality or delivery authority.

## Runner handoff

Only an operator already assigned an approved regression runner should use capture-ci. The operator must verify the assignment outside the tool. The assignment JSON has exactly six nonempty text fields named job, runner, operator, reviewer, authorization_ref and regression_identity. Use the decimal effective UID and GID joined by a colon for regression_identity. Pass an independently supplied SHA-256. Use a fresh private output directory. Do not use a public return folder.

```sh
"$pinned_python" -B workbench.py capture-ci "$assignment" "$assignment_sha256" "$output"
python -B workbench.py review "$output" "$receipt"
```

The capture checks effective identity and interpreter hash, then exchanges a random payload and acknowledgment on a temporary Unix stream socket. It never starts a regression. Retain the assignment, trace, record and raw operator log. Exit 3 means review is still required. Failures exit 2. A trace without a matching record is incomplete and rejects intake.

A v1 runner record remains a declaration. For v2 use the same fields and set schema to mwb-runner-evidence/2. The log must point to a hash-bound JSON trace. See tests/test_r05.py for the two layouts. CI verifies nonempty byte counts, matching hashes, operation order, errno and cleanup. The OCI profile compares the pinned image, invocation, root and application process IDs, parent IDs, kernel mapping text and cgroup v2 membership. Supply a separate enforcement_log containing cpu.max, memory.max and before/after counters from the same container. This profile needs increases in both nr_throttled and memory.events max (field memory_events_max). Collect existing approved observations only. Other evidence formats and quiet counters require manual review and cannot establish enforcement through this profile. No engine is started here.

The PDF and record use the same operator, runner, decision and reviewer fields. Use the CI sent digest or OCI cgroup path as applicable. A conflicting form rejects the packet. Structured observations can still be fabricated. Independently verify job authority, raw logs and signatures. Neither evidence profile grants qualification.

Every inventory path distinguishes OPEN, FORM_ONLY, INVENTORY_ONLY and BOTH_REQUIRE_REVIEW. This compares presence only. The two sources must still be checked for semantic agreement, signed revisions and applicability. No form populates the inventory. Roof approvals remain unverified and no study is authorized.

## R06 cross-checks

All commands below are offline and exit 3 when review remains held. Exit 2 rejects invalid or incompatible evidence. Use separately retained SHA-256 values supplied through a trusted channel. The new comparison documents are optional review inputs. Keep original deliveries intact.

### Source delivery

```sh
python -B workbench.py delivery "$folder" "$comparison" "$comparison_sha256"
```

The comparison JSON uses schema mwb-delivery-comparison/1. The index, core, successor and delivered_bytes keys each contain a relative path and sha256. Core additionally has ref and tip. Successor has ref. Use the original index format consumed by sources. Set request_path and snapshot_path to relative paths inside the folder. Supply two self-contained bundles and the separately delivered successor archive. The index controlling_ref must equal the core ref. The core tip must match the recorded full commit. The successor ref must peel to the full successor commit in the index. Both bundles are read independently in temporary bare repositories. The successor archive hash checks custody only. Its correspondence to the Git tree requires the delivery manifest and producer review. No signature or historical calculation is authenticated here.

### Independent job assignment

```sh
python -B workbench.py job "$folder" CI "$assignment" "$assignment_sha256"
python -B workbench.py job "$folder" OCI "$web_assignment" "$web_assignment_sha256"
```

Use the original assignment and trace from capture-ci. The CI profile checks the 32-byte request and 35-byte reply lengths. The web assignment uses job, runner, operator, reviewer, authorization_ref, image, engine and requested from the OCI record. Capture the preassigned assignment_sha256 in the trace and enforcement log at observation time. Keep older unbound evidence for separate review. Never retrofit a missing pin. The job command compares machine records with the assignment. Run review separately for any returned PDF. Neither comparison verifies the human signatory or grants execution.

### Archived flag incidence

```sh
python -B workbench.py flag-map "$baseline_csv_gz" "$guarded_csv_gz"
```

Only the two pinned location maps are supported. The map command distinguishes face and cell IDs. It joins determinant cell IDs to MSH elements and counts each owner and neighbour of strict faces once. The resulting set includes adjacent cells that have no determinant failure. Signatures report combinations per element, without nonorthogonality warnings. Comparisons rely on unchanged element numbering for this archived pair. No metric is recomputed and no topology is altered.

Review schema 6 also summarizes the four cases by five owners. Counts under Both present are pending documentary comparison. Zero gaps cannot release a physical case.

## R06 follow-up checks

The delivery comparison requires distinct SHA-256 identities across the comparison document, index, core and successor bundles, delivered archive, workshop and handoff records, object request and source snapshot. A renamed copy still counts as repeated evidence. A rejection requires manual reconciliation with the source custodian.

The runner reader rejects explicit errors, nonzero or malformed errno and exit codes, and contradictory decisions on the record, trace, stream operations or enforcement observations. Legacy declarations remain declarations. Matching records do not authenticate a runner. Run the focused offline controls with `python -B -m unittest -v tests.test_conflicts`.
