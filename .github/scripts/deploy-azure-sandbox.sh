#!/usr/bin/env bash
set -euo pipefail
umask 077

root=infra/terraform/envs/azure-sandbox
work_dir=$(mktemp -d)
trap 'rm -rf "$work_dir"' EXIT
export TF_VAR_postgres_password_version="${AZURE_POSTGRES_PASSWORD_VERSION:-1}"
plan_options=(-lock-timeout=5m -input=false -no-color -out="$work_dir/sandbox.tfplan")

read_company_state() {
  if ! terraform -chdir="$root" state pull >"$work_dir/state.json" 2>"$work_dir/state-error"; then
    echo "Company state could not be read." >&2
    return 1
  fi
  if [ -s "$work_dir/state.json" ] &&
     ! jq -e '.resources | type == "array"' "$work_dir/state.json" >/dev/null; then
    echo "Company state has an unexpected format." >&2
    return 1
  fi
}

apps_in_company_state() {
  [ -s "$work_dir/state.json" ] &&
    jq -e 'any(.resources[]?; ((.module // "") | startswith("module.app_hosting[")))' \
      "$work_dir/state.json" >/dev/null
}

build_scan_and_push() {
  local registry_name registry_server service dockerfile image
  registry_name=$(terraform -chdir="$root" output -raw acr_name)
  registry_server=$(terraform -chdir="$root" output -raw acr_login_server)
  mkdir -p "$RUNNER_TEMP/azure-trivy"
  for service in registry controller agent; do
    case "$service" in
      agent) dockerfile=agent/Dockerfile ;;
      *) dockerfile="services/$service/Dockerfile" ;;
    esac
    image="$registry_server/fleet-ops/$service:$GITHUB_SHA"
    docker build --file "$dockerfile" --tag "$image" \
      --label "org.opencontainers.image.revision=$GITHUB_SHA" .
    bash .github/scripts/scan-release-image.sh "$image" "$RUNNER_TEMP/azure-trivy/$service.json"
  done
  az acr login --name "$registry_name" --only-show-errors >/dev/null
  for service in registry controller agent; do
    docker push "$registry_server/fleet-ops/$service:$GITHUB_SHA"
  done
}

migrate_database() {
  local group job execution result attempt
  group=$(terraform -chdir="$root" output -raw resource_group_name)
  job=$(terraform -chdir="$root" output -raw migration_job_name)
  if ! execution=$(az containerapp job start --resource-group "$group" --name "$job" \
    --query name --output tsv --only-show-errors 2>"$work_dir/migration.log") || [ -z "$execution" ]; then
    echo "Could not start the company database migration job." >&2
    return 1
  fi
  for ((attempt = 0; attempt < 60; attempt++)); do
    if result=$(az containerapp job execution show --resource-group "$group" --name "$job" \
      --job-execution-name "$execution" --query properties.status --output tsv \
      --only-show-errors 2>>"$work_dir/migration.log"); then
      case "$result" in
        Succeeded)
          echo "Database migration completed." >> "$GITHUB_STEP_SUMMARY"
          return 0
          ;;
        Failed | Stopped | Degraded)
          echo "The company database migration did not succeed. Inspect its job logs." >&2
          return 1
          ;;
      esac
    fi
    sleep 10
  done
  echo "Timed out waiting for the company database migration job." >&2
  return 1
}

case "${AZURE_OPERATION:?Choose an approved company sandbox operation}" in
  azure-plan)
    export TF_VAR_deploy_apps=true
    ;;
  azure-foundation)
    # A foundation run is only for new environments, so it cannot remove live apps.
    read_company_state
    if apps_in_company_state; then
      echo "App hosting exists. Use azure-apply for an existing sandbox." >&2
      exit 1
    fi
    export TF_VAR_deploy_apps=false
    ;;
  azure-apply)
    export TF_VAR_deploy_apps=true
    build_scan_and_push
    ;;
  azure-destroy)
    read_company_state
    group_id="/subscriptions/${TF_VAR_subscription_id:?Set the company subscription}/resourceGroups/${TF_VAR_name_prefix:?Set the sandbox name prefix}-rg"
    if ! [ -s "$work_dir/state.json" ] || ! jq -e --arg group_id "$group_id" '
      any(.resources[]?;
        .mode == "managed" and .type == "azurerm_resource_group" and
        .name == "this" and .module == null and
        any(.instances[]?;
          ((.attributes.id // "") | ascii_downcase) == ($group_id | ascii_downcase)))
    ' "$work_dir/state.json" >/dev/null; then
      echo "Company state does not contain the expected sandbox resource group." >&2
      exit 1
    fi
    export TF_VAR_deploy_apps=false
    if apps_in_company_state; then
      export TF_VAR_deploy_apps=true
    fi
    plan_options=(-destroy "${plan_options[@]}")
    ;;
  *)
    echo "Unrecognized company sandbox operation" >&2
    exit 1
    ;;
esac

# Saved cloud plans and provider output can contain company resource information.
# Keep them inside this restricted job and publish only aggregate change counts.
if ! terraform -chdir="$root" plan "${plan_options[@]}" \
  >"$work_dir/plan.log" 2>&1; then
  echo "Company Azure plan failed. Inspect using an approved company runner." >&2
  exit 1
fi
grep -E '^Plan: [0-9]+ to add, [0-9]+ to change, [0-9]+ to destroy\.$|^No changes\.' \
  "$work_dir/plan.log" | tee -a "$GITHUB_STEP_SUMMARY" || true

if [ "$AZURE_OPERATION" != azure-plan ]; then
  if ! terraform -chdir="$root" apply -lock-timeout=5m -input=false -no-color "$work_dir/sandbox.tfplan" \
    >"$work_dir/apply.log" 2>&1; then
    echo "Company Azure apply failed. Inspect using an approved company runner." >&2
    exit 1
  fi
  if [ "$AZURE_OPERATION" = azure-destroy ]; then
    echo "Applied the saved company sandbox destroy plan." >> "$GITHUB_STEP_SUMMARY"
  else
    echo "Applied the saved company sandbox configuration plan." >> "$GITHUB_STEP_SUMMARY"
  fi
fi

if [ "$AZURE_OPERATION" = azure-apply ]; then
  migrate_database
fi
