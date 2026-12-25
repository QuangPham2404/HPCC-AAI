#!/usr/bin/env bash
# Accumulated Tools verification up to TOOLS-02.
exec bash "$(dirname "${BASH_SOURCE[0]}")/../tools_common/run_suites.sh" tools02 tools01
