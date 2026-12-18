"""pytest loads this before any spec file: the environment every spec runs in has no credential."""

import os

from no_credentials import strip

strip(os.environ)
