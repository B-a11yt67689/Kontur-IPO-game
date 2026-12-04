"""Opt-in CORS for a local browser frontend."""

import os
import re

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


def configure_dev_cors(app: FastAPI) -> None:
    origin = os.environ.get("IPO_DEV_ORIGIN")
    if origin is None:
        return
    match = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):([1-9][0-9]{0,4})", origin)
    if match is None or int(match[1]) > 65535 or match[1] == "80":
        raise ValueError(
            "IPO_DEV_ORIGIN must be a local HTTP origin with a non-default port"
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin],
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type"],
    )
