import json

from apps.api.app.config import ROOT, Settings
from apps.api.app.main import create_app

if __name__ == "__main__":
    target = ROOT / "packages/contracts/openapi.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    app = create_app(Settings(provider="extractive", database_url=""))
    target.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
