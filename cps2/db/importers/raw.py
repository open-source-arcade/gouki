"""raw-only: files kept as layer-0 bytes and nothing more -- code, images, built pages, prose.

Claimed by an EXPLICIT list of kinds. A tracked file of any other kind that no parsing importer claims is
UNCLAIMED and fails the check: that is how a new data format gets noticed instead of silently skipped.
Lua is code here unless the lua-data importer also claims it (that importer is primary when it does).
"""
from . import importer

RAW_KINDS = {
    "py", "lua", "sh", "cpp", "c", "h",                  # code (Python tables are ALSO read by py-tables)
    "js",                                                # browser code (web/resavior/, the published explorer)
    "png", "jpg", "gif",                                 # images
    "html",                                              # built wikis / generated pages (their sources are tracked)
    "md",                                                # prose outside the wiki
    "ini", "conf", "gitignore", "gitmodules",            # tool configuration
    "submodule",                                         # reference/ gitlinks: READ-ONLY, their commit is recorded
}


def _kind(path, mode):
    from cps2.db.core import kind_of
    return kind_of(path, mode)


GIT_HOOKS = "tools/githooks/"                            # extensionless shell scripts git runs by name
TEST_DATA = "tests/data/"                                # test fixtures: expected outputs and samples, bytes only


@importer("raw-only", claims=lambda p, m: _kind(p, m) in RAW_KINDS or p.startswith(GIT_HOOKS) or p.startswith(TEST_DATA), order=0)
def run(ctx, paths):
    """nothing to parse: layer 0 already holds the bytes."""
