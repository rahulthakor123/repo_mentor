from repo_mentor.features.setup_guide import SetupGuideFeature
from repo_mentor.ingestion.architecture import build_architecture, to_mermaid
from repo_mentor.ingestion.loader import SourceFile
from repo_mentor.ingestion.setup_facts import build_setup_facts


def test_setup_facts_discovers_node_monorepo():
    files = [
        SourceFile("README.md", "markdown", "# Demo\n"),
        SourceFile(
            "backend/package.json",
            "json",
            '{"main": "index.js", "scripts": {"dev": "node index.js"}, "dependencies": {"express": "^4.18.0", "dotenv": "^16.0.0"}}',
        ),
        SourceFile("backend/index.js", "javascript", "const port = process.env.PORT;\n"),
        SourceFile(
            "frontend/package.json",
            "json",
            '{"scripts": {"dev": "vite"}, "dependencies": {"react": "^18.0.0", "vite": "^5.0.0"}}',
        ),
        SourceFile("frontend/src/App.jsx", "javascript", "const url = import.meta.env.VITE_API_URL;\n"),
    ]
    facts = build_setup_facts(files)
    assert facts.language == "node"
    assert len(facts.subprojects) == 2
    assert facts.subprojects[0]["path"] == "backend"
    assert facts.subprojects[0]["run_cmd"] == "npm run dev"
    assert facts.subprojects[0]["env_vars"] == ["PORT"]
    assert "VITE_API_URL" in facts.subprojects[1]["env_vars"]

    guide = "".join(SetupGuideFeature(None, None, lambda _r: facts).run_stream("r", "https://github.com/u/r")[0])
    assert "2 subprojects" in guide
    assert "| `backend` |" in guide
    assert "`express`" in guide


def test_architecture_supports_js_ts_and_express_routes():
    files = [
        SourceFile("server/index.js", "javascript", "import { app } from './app.js';\n"),
        SourceFile(
            "server/app.js",
            "javascript",
            "import express from 'express';\nexport const app = express();\napp.post('/api/login', loginHandler);\n",
        ),
        SourceFile("client/src/App.jsx", "javascript", "import { api } from '@/lib/api';\nexport function App() {}\n"),
        SourceFile("client/src/lib/api.js", "javascript", "export function api() {}\n"),
        SourceFile("server/__tests__/app.test.js", "javascript", "import { app } from '../app.js';\n"),
    ]
    arch = build_architecture(files)
    assert arch["language"] == "javascript"
    assert len(arch["nodes"]) == 4  # test file excluded
    assert ("server/index.js", "server/app.js") in arch["edges"]
    assert ("client/src/App.jsx", "client/src/lib/api.js") in arch["edges"]
    assert arch["routes"] == [{"method": "POST", "path": "/api/login", "func": "loginHandler", "file": "server/app.js"}]
    mermaid = to_mermaid(arch)
    assert "-->" in mermaid
