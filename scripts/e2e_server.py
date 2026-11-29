import logging
import tempfile
from dataclasses import replace
from pathlib import Path

import uvicorn

from apps.api.app.access import create_workspace, new_account
from apps.api.app.config import ROOT, Settings
from apps.api.app.fixtures import load_demo
from apps.api.app.main import create_app

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    data = ROOT / ".data"
    data.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="browser-", dir=data) as directory:
        settings = replace(Settings(), database_url="", data_dir=Path(directory), provider="extractive",
                           origin="http://127.0.0.1:38120", inline_worker=True)
        application = create_app(settings)
        database = application.state.db
        database.migrate()
        with database.tx(write=True) as cx:
            user = new_account(cx, "browser-admin", "local-synthetic-credentials", operator=True)["id"]
            workspace = create_workspace(cx, user, "Centro de conocimiento")["id"]
            load_demo(cx, settings, user, workspace)
        uvicorn.run(application, host="127.0.0.1", port=38120, access_log=False)
