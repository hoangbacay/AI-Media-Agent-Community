"""Run the tools without installing anything. Needs Python 3.11 or newer."""

# SPDX-License-Identifier: MIT
import sys
import os

if sys.version_info < (3, 11):
    sys.exit("AI Media Agent needs Python 3.11 or newer.")
sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "src")
)

from ai_media_agent.cli import main  # noqa: E402

sys.exit(main())
