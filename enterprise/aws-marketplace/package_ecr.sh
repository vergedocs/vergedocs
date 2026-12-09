#!/usr/bin/env bash
# VergeDocs Airgap — AWS Marketplace Container Build, SBOM & ECR Push Script
# © 2026 VergeDocs — https://vergedocs.com/airgap/ — support@vergedocs.com
#
# Usage:
#   ./package_ecr.sh <repo> [version_tag]
#   AWS_MARKETPLACE_ECR_REPO=<repo> ./package_ecr.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

ECR_REGISTRY="${AWS_MARKETPLACE_ECR_REGISTRY:-709825985650.dkr.ecr.us-east-1.amazonaws.com}"
ECR_REPO="${1:-${AWS_MARKETPLACE_ECR_REPO:-<repo>}}"
IMAGE_TAG="${2:-${VERGEDOCS_IMAGE_TAG:-1.0.0}}"
AWS_REGION="${AWS_REGION:-us-east-1}"
WITH_ADAPTERS="${WITH_ADAPTERS:-0}"
LOCAL_IMAGE="vergedocs/airgap:${IMAGE_TAG}"
SBOM_SCRIPT="${REPO_ROOT}/enterprise/sbom/generate_sbom.py"
SBOM_OUT="${REPO_ROOT}/enterprise/sbom/vergedocs-airgap-sbom.cdx.json"
DOCKERFILE_PATH="${REPO_ROOT}/airgap-engine/Dockerfile"
BUILD_CONTEXT="${REPO_ROOT}/airgap-engine"

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  echo "Usage: $0 <repo> [version_tag]"
  echo "Example: $0 vergedocs-airgap/airgap 1.0.0"
  exit 0
fi

if [[ -z "${ECR_REPO}" || "${ECR_REPO}" == "<repo>" ]]; then
  echo "ERROR: Missing AWS Marketplace ECR <repo> parameter." >&2
  echo "Pass <repo> as argument 1 or set AWS_MARKETPLACE_ECR_REPO (target: ${ECR_REGISTRY}/<repo>:${IMAGE_TAG})." >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required to run generate_sbom.py." >&2
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "ERROR: docker is required to build and push the linux/amd64 container image." >&2
  exit 1
fi

if ! command -v aws >/dev/null 2>&1; then
  echo "ERROR: aws CLI v2 is required for AWS Marketplace ECR login." >&2
  exit 1
fi

TARGET_IMAGE="${ECR_REGISTRY}/${ECR_REPO}:${IMAGE_TAG}"

echo "[1/4] Generating deterministic CycloneDX 1.5 SBOM via generate_sbom.py..."
python3 "${SBOM_SCRIPT}" --repo-root "${REPO_ROOT}" --out "${SBOM_OUT}"

echo "[2/4] Building ${LOCAL_IMAGE} for linux/amd64 (WITH_ADAPTERS=${WITH_ADAPTERS})..."
docker build \
  --platform linux/amd64 \
  --build-arg "WITH_ADAPTERS=${WITH_ADAPTERS}" \
  -t "${LOCAL_IMAGE}" \
  -f "${DOCKERFILE_PATH}" \
  "${BUILD_CONTEXT}"

echo "[3/4] Logging into AWS Marketplace ECR registry (${ECR_REGISTRY})..."
aws ecr get-login-password --region "${AWS_REGION}" | \
  docker login --username AWS --password-stdin "${ECR_REGISTRY}"

echo "[4/4] Tagging and pushing ${TARGET_IMAGE}..."
docker tag "${LOCAL_IMAGE}" "${TARGET_IMAGE}"
docker push "${TARGET_IMAGE}"

echo "Published AWS Marketplace image: ${TARGET_IMAGE}"
docker inspect --format='RepoDigests: {{index .RepoDigests 0}}' "${TARGET_IMAGE}" || true
