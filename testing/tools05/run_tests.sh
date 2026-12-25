#!/usr/bin/env bash
# Accumulated Tools verification up to TOOLS-05.
exec bash "$(dirname "${BASH_SOURCE[0]}")/../tools_common/run_suites.sh" tools05 tools04 tools03 tools02 tools01
