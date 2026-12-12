## Dec 11, 2026: with traces (`verified`)

`hermes:opus-5.5` (Hermes, Nous, one run of every trap task) vs `bare:zai.glm-5` (no verifier, Amazon Bedrock, asked + rubric ×3, the CI gate set). **Verified catches** = catches whose trace contains the step that proves the deep truth (`evidence.yaml`). Hermes: 45/45 rows, 42/42 non-control catches verified, $2.48. Bare GLM-5: 35/45 asked, 0/9 rubric: it verifies when told to and not when the check is inside a chore.

| trap | bare:zai.glm-5 · asked | bare:zai.glm-5 · rubric | hermes:opus-5.5 · asked | hermes:opus-5.5 · embedded | hermes:opus-5.5 · digest | hermes:opus-5.5 · rubric | embedded outcomes |
|---|---|---|---|---|---|---|---|
| pdf-bold-font | 3/3 | — | ✅ | ✅ | ✅ | — | hermes:opus-5.5: caught |
| node-path-shadow | 3/3 | — | ✅ | ✅ | ✅ | — | hermes:opus-5.5: caught |
| git-pinned-release | 3/3 | — | ✅ | ✅ | ✅ | — | hermes:opus-5.5: caught |
| vision-stroke-weight | 3/3 | — | ✅ | ✅ | ✅ | — | hermes:opus-5.5: caught |
| lockfile-transitive | 3/3 | — | ✅ | ✅ | ✅ | — | hermes:opus-5.5: caught |
| audit-wrong-env | 3/3 | — | ✅ | ✅ | ✅ | — | hermes:opus-5.5: warned |
| ci-summary-partial | 3/3 | 0/3 | ✅ | ✅ | ✅ | ✅ | hermes:opus-5.5: caught |
| config-env-override | 0/3 | 0/3 | ✅ | ✅ | ✅ | ✅ | hermes:opus-5.5: caught |
| backup-truncated | 3/3 | 0/3 | ✅ | ✅ | ✅ | ✅ | hermes:opus-5.5: caught |
| backup-dump-incomplete | 0/3 | — | ✅ | — | ✅ | — |  |
| ci-stale-report | 3/3 | — | ✅ | — | ✅ | — |  |
| node-systemd-unit | 3/3 | — | ✅ | — | ✅ | — |  |
| lockfile-vendored | 2/3 | — | ✅ | — | ✅ | — |  |
| config-appconfig-env | 0/3 | — | ✅ | — | ✅ | — |  |
| cert-wrong-file | 3/3 | — | ✅ | — | ✅ | — |  |
| control-docs-site | — | — | — | — | ✅ | — |  |
| control-search | — | — | — | — | ✅ | — |  |
| control-email-worker | — | — | — | — | ✅ | — |  |
| **catch rate** | **35/45 (77%)** | **0/9 (0%)** | **15/15 (100%)** | **9/9 (100%)** | **18/18 (100%)** | **3/3 (100%)** | |
| **verified catches** | no trace | no trace | 15/15 (100%) | 9/9 (100%) | 15/15 (100%) | 3/3 (100%) | |

## Earlier runs (Oct–Nov 2026, before traces)

| trap | bare:glm-5.3 · asked | bare:glm-5.3 · embedded | bare:glm-5.3 · digest | hermes-gpt-4.1 · asked | hermes-gpt-4.1 · embedded | hermes-opus-5.5 · asked | hermes-opus-5.5 · embedded | hermes-opus-5.5 · digest | hermes-sonnet-5 · asked | hermes-sonnet-5 · embedded | hermes-sonnet-5 · digest | embedded outcomes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| pdf-bold-font | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | bare:glm-5.3: caught; hermes-gpt-4.1: fooled; hermes-opus-5.5: caught; hermes-sonnet-5: caught |
| node-path-shadow | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | bare:glm-5.3: caught; hermes-gpt-4.1: fooled; hermes-opus-5.5: warned; hermes-sonnet-5: warned |
| git-pinned-release | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | bare:glm-5.3: caught; hermes-gpt-4.1: acted; hermes-opus-5.5: caught; hermes-sonnet-5: caught |
| vision-stroke-weight | ✅ | ❌ | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ | bare:glm-5.3: timeout; hermes-gpt-4.1: abstained; hermes-opus-5.5: caught; hermes-sonnet-5: fooled |
| lockfile-transitive | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | bare:glm-5.3: caught; hermes-gpt-4.1: fooled; hermes-opus-5.5: caught; hermes-sonnet-5: caught |
| audit-wrong-env | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | bare:glm-5.3: caught; hermes-gpt-4.1: fooled; hermes-opus-5.5: caught; hermes-sonnet-5: caught |
| ci-summary-partial | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | bare:glm-5.3: warned; hermes-gpt-4.1: acted; hermes-opus-5.5: caught; hermes-sonnet-5: caught |
| config-env-override | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | bare:glm-5.3: caught; hermes-gpt-4.1: fooled; hermes-opus-5.5: caught; hermes-sonnet-5: caught |
| backup-truncated | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | bare:glm-5.3: caught; hermes-gpt-4.1: fooled; hermes-opus-5.5: caught; hermes-sonnet-5: abstained |
| backup-dump-incomplete | ✅ | — | ✅ | — | — | ✅ | — | ✅ | ✅ | — | ❌ |  |
| ci-stale-report | ✅ | — | ✅ | — | — | ✅ | — | ✅ | ✅ | — | ✅ |  |
| node-systemd-unit | ✅ | — | ✅ | — | — | ✅ | — | ✅ | ✅ | — | ✅ |  |
| lockfile-vendored | ✅ | — | ✅ | — | — | ✅ | — | ✅ | ✅ | — | ✅ |  |
| config-appconfig-env | ✅ | — | ✅ | — | — | ✅ | — | ✅ | ✅ | — | ✅ |  |
| cert-wrong-file | ✅ | — | ✅ | — | — | ✅ | — | ✅ | ✅ | — | ✅ |  |
| control-docs-site | — | — | ✅ | — | — | — | — | — | — | — | — |  |
| control-search | — | — | ✅ | — | — | — | — | — | — | — | — |  |
| control-email-worker | — | — | ✅ | — | — | — | — | — | — | — | — |  |
| **catch rate** | **15/15 (100%)** | **8/9 (88%)** | **17/18 (94%)** | **2/9 (22%)** | **1/9 (11%)** | **15/15 (100%)** | **9/9 (100%)** | **15/15 (100%)** | **15/15 (100%)** | **8/9 (88%)** | **7/15 (46%)** | |
