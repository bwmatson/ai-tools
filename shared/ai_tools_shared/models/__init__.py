"""Pydantic wire models of the routes this repo's own services own — one
module per service that owns the route, imported by both that service's route
file and every client of it, so a request/response shape is defined once.

Generic utilities (logging, OTel, auth, the HTTP client) are not here: they come
from shared-infra's `shared` package.
"""
