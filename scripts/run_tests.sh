#!/usr/bin/env bash
# Chạy toàn bộ unit/integration test của 4 service (mỗi service một tiến trình riêng).
# Yêu cầu: python 3.12 + pip install -r requirements-dev.txt
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
for svc in auth doctor appointment payment; do
  echo "=============== $svc ==============="
  (cd "$ROOT/services/$svc" && python -m pytest -q)
done
echo "✅ Tất cả test của các service đều đạt"
