"""The HTTP API, a router for each thing it is about.

`state` is what one app shares between requests; `lookups`, `saved_files` and
`labelled` are the work the handlers have in common.
"""

from src.routes import exports, files, folders, images, jobs, model_output, navigation, projects

# In the order they are matched and listed.
ROUTERS = tuple(
    module.router
    for module in (folders, projects, files, navigation, images, model_output, exports, jobs)
)
