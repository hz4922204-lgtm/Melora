# -*- coding: utf-8 -*-
"""Single source of truth for the app version.

``installer/Melora.iss`` carries the same version for the installer; the
release script updates both files together and ``tests/test_release_metadata``
checks that they agree.
"""

APP_NAME = "Melora"
APP_VERSION = "1.1.1"
