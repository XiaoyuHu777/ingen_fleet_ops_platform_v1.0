# Azure sandbox

Week 7 delivers the Azure configuration, schema validation and a provider-mocked plan. A live deployment requires the company sandbox, which is unavailable. Use the local environment for the deployed demonstration. Every live action below requires company credentials, the approved subscription and a manually reviewed GitHub `azure-sandbox` environment.

## Credential-free validation

Run from the repository root with Terraform 1.11.3. The signed AzureRM provider is locked at 4.62.0 for Mac ARM and Linux x86-64. The initial download needs access to the public Terraform Registry and HashiCorp release server.

```sh
terraform fmt -check -recursive infra/terraform
terraform -chdir=infra/terraform/envs/azure-sandbox init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/terraform/envs/azure-sandbox validate
terraform -chdir=infra/terraform/envs/azure-sandbox test -filter=tests/sandbox.tftest.hcl -verbose
```

The test creates a synthetic plan with mock resource values and checks the application and backing services, first-release foundation, cross-vault references, private storage, TLS ingress and the Alembic job. All runs use `command = plan`. Terraform 1.11's mock provider echoes the write-only database password, so the mock runs supply the database module outputs. `terraform validate` checks the database module against the actual AzureRM provider schema. Azure region quotas, service reachability, real plan behavior and deployment require company access. Keep `backend.azurerm.tf.example` as an example during offline validation.

The December 9 verification returned **5 passed, 0 failed**. The synthetic plans proposed 41 additions for the sandbox with apps and 20 for the foundation. Both counts exclude the mocked database module. Formatting, provider schema validation and recursive TFLint passed. Checkov 3.4.2 reported 33 passes, zero failures and 13 resource-level exceptions with inline rationale.

The six module READMEs use terraform-docs 0.20.0. When changing a module interface, regenerate its README from the repository root:

```sh
terraform-docs markdown table --output-file README.md --output-mode inject infra/terraform/modules/storage
```

## Workloads and data

| Component | Azure configuration |
| --- | --- |
| Network | One VNet with dedicated Container Apps and PostgreSQL delegated subnets, a third subnet for the Blob private endpoint, and subnet NSGs. Choose a CIDR that fits company routing. |
| Container Registry | Standard ACR with admin and anonymous pull disabled. Registry, Controller and migration pull via scoped managed identities. The release identity pushes scanned, SHA-tagged images using its ACR role. |
| App hosting | Internal Container Apps environment with private DNS and TLS-only Registry and Controller ingress from the VNet. Container Apps probes check `/healthz` and `/readyz`. The Controller still arbitrates leadership with PostgreSQL. A manual Container Apps Job uses the release's Registry image for `alembic upgrade head`. |
| Database | PostgreSQL 16 Flexible Server, delegated subnet and linked private DNS. Public access is disabled. Applications verify the server certificate and hostname. The single-region sandbox uses a dedicated database login and short regional backup retention. |
| Blob storage | Private endpoint + DNS, private container and no Shared Key access. The Registry identity has Blob data permissions at the artifact container. Blob versioning and soft-delete retention supplement the application's conditional writes. |
| Monitoring | Log Analytics receives Container Apps logs, ACR access/repository events, PostgreSQL logs and Blob read/write/delete events. Workspace ingestion is capped by default. |

The uploaded bundle stays in Blob. Robots retrieve and verify the signed bundle through the Registry instead of getting direct Blob access. `ARTIFACT_TRUST_BUNDLE` is a Key Vault-backed JSON object containing only public PEMs, keyed by their signing key IDs. Keep private signing keys in the signer and update the trust bundle using the rotation drill.

## Company access required for a future deployment

1. Ask the company to approve the sandbox subscription, resource group name, region, expiry, owner, cost centre, and budget alert. Register `Microsoft.App`, `Microsoft.ContainerRegistry`, `Microsoft.DBforPostgreSQL`, `Microsoft.Insights`, `Microsoft.ManagedIdentity`, `Microsoft.Network`, `Microsoft.OperationalInsights` and `Microsoft.Storage` in the target subscription. The provider is configured to leave registration to the company.
2. Provision a separate state account/container and Key Vault under company ownership. Treat Terraform state and saved live plans as sensitive. Use a private state container with Blob versioning, soft delete and network access from the approved runner. Give the deployment identity `Storage Blob Data Contributor` at the state container scope. Azure Blob leases supply state locking. Copy `backend.azurerm.tf.example` to `backend.azurerm.tf` and populate backend settings from `backend.hcl.example` only in the gated job. The backend uses Entra OIDC, and the workflow supplies the tenant, client and subscription IDs.
3. In GitHub, protect the `azure-sandbox` environment with manual reviewers and restrict it to the default branch. Configure federated credentials for that environment, exact repository and audience. Grant the deployment identity resource management for the sandbox, scoped role-assignment rights for the workload identities and secret grants, and ACR image push rights for the release identity. Limit access to the sandbox and specific Key Vault secrets. Enable Azure Resource Manager authentication on ACR so Container Apps can use their managed pull identities. Keep credentials and real `.tfvars` outside Git.
4. Provision a Key Vault using Azure RBAC that Container Apps can reach. Create references for PostgreSQL, separate operator and evaluator API keys, and the public trust bundle. Match the database secret value to `TF_VAR_postgres_admin_password` at first provision. The password variable is sensitive and ephemeral, and the provider field is write-only. Terraform receives the value only through the protected job environment. Rotate by coordinating the database and vault update and incrementing `postgres_password_version`.
5. On a new sandbox, use the gated foundation action first to create ACR before the image push. That action uses `deploy_apps=false` and is valid only before any app hosting resources enter state. For the full deployment use `deploy_apps=true`, scan and push the same SHA-tagged images, review the Azure plan, apply, and run the migration job for that SHA. The state account, vault and deployment identity are prerequisites owned separately from this disposable stack.
6. From an approved VNet-connected client or runner, verify private DNS and TLS, each service's health/readiness, an authenticated Registry operation, and the publish-to-rollout path. The deployment workflow can start the migration job via the control plane. Accessing internal endpoints requires VNet connectivity. Verify budget and record actual cost if the company later authorizes this path.
7. At session end, preview `terraform plan -destroy` from the approved company runner with the same backend and sandbox inputs. Dispatch `azure-destroy` on the default branch and obtain the environment approval. The workflow validates the sandbox resource group in state, generates a fresh saved destroy plan and applies that plan. Cleanup can proceed after a failed deployment because it is independent of the quality and image jobs. Verify the sandbox resources are gone, record the actual cost and retain the company-owned state and vault under their existing lifecycle.

## Reference documentation

- [AzureRM state backend and locking](https://developer.hashicorp.com/terraform/language/backend/azurerm)
- [Terraform provider mocking](https://developer.hashicorp.com/terraform/language/tests/mocking)
- [Container Apps networking](https://learn.microsoft.com/azure/container-apps/networking)
- [Container Apps Key Vault references](https://learn.microsoft.com/azure/container-apps/manage-secrets)
- [Azure Database for PostgreSQL network integration](https://learn.microsoft.com/azure/postgresql/flexible-server/concepts-networking-private)
- [Azure Blob private endpoints](https://learn.microsoft.com/azure/storage/common/storage-private-endpoints)
