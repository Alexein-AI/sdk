here="$(cd "$(dirname "${BASH_SOURCE[0]:-${(%):-%x}}")" && pwd)"
export npm_config_registry=http://localhost:4873/
export npm_config_cache="$here/.cache/npm"
export npm_config_update_notifier=false
export UV_INDEX="rehearsal=http://localhost:8070/simple/"
export UV_CACHE_DIR="$here/.cache/uv"
export UV_TOOL_DIR="$here/.cache/uv-tools"
echo "Alexein release rehearsal: npm -> localhost:4873, uv -> localhost:8070 (this terminal only)"
