#!/usr/bin/env bash
# check_prerequisites.sh — verify lm-eval is installed, install if missing
set -euo pipefail

echo "=== Eval Harness Prerequisites Check ==="

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found. Install Python 3.9+ first."
    exit 1
fi

PYTHON_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "Python: ${PYTHON_VERSION}"

# Check lm-eval
if python3 -c "import lm_eval" 2>/dev/null; then
    LM_EVAL_VERSION=$(python3 -c "import lm_eval; print(lm_eval.__version__)" 2>/dev/null || echo "unknown")
    echo "lm-eval: ${LM_EVAL_VERSION} (installed)"
else
    echo "lm-eval not found. Installing..."
    pip install "lm-eval[api]" --quiet
    if python3 -c "import lm_eval" 2>/dev/null; then
        LM_EVAL_VERSION=$(python3 -c "import lm_eval; print(lm_eval.__version__)" 2>/dev/null || echo "unknown")
        echo "lm-eval: ${LM_EVAL_VERSION} (just installed)"
    else
        echo "ERROR: Failed to install lm-eval."
        exit 1
    fi
fi

# Check curl for endpoint probing
if ! command -v curl &>/dev/null; then
    echo "WARNING: curl not found — endpoint detection will require manual model name."
fi

# Check optional: jq for JSON parsing
if command -v jq &>/dev/null; then
    echo "jq: available"
else
    echo "jq: not found (optional, scripts use Python JSON parsing as fallback)"
fi

echo ""
echo "=== All prerequisites satisfied ==="
exit 0
