"""Root conftest: loads the framework's pytest plugins (they must be registered at the top level)."""

pytest_plugins = [
    "framework.plugins.loanpath_server",
    "framework.plugins.browser",
    "framework.plugins.traceability",
    "framework.plugins.reporting",
]
