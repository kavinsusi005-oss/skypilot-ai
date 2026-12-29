"""Integrated coding agent supporting project scaffolding, diff previews, commands, and debugging."""

from __future__ import annotations

import difflib
import logging
import re
import subprocess
from pathlib import Path
from typing import Any

from app.agents.llm_client import LLMClient
from app.security.permissions import PermissionManager, RiskLevel
from app.security.workspace import WorkspaceGuard

logger = logging.getLogger("skypilot.coding")

_TEMPLATES: dict[str, dict[str, str]] = {
    "python": {
        "main.py": 'def main() -> None:\n    print("Hello from SKYPILOT AI Python project!")\n\n\nif __name__ == "__main__":\n    main()\n',
        "requirements.txt": "# Add project dependencies here\n",
        "README.md": "# {name}\n\nCreated with SKYPILOT AI.\n",
    },
    "html": {
        "index.html": '<!doctype html>\n<html lang="en">\n<head>\n  <meta charset="UTF-8" />\n  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n  <title>{name}</title>\n  <link rel="stylesheet" href="style.css" />\n</head>\n<body>\n  <h1>{name}</h1>\n  <script src="app.js"></script>\n</body>\n</html>\n',
        "style.css": "body { font-family: system-ui, sans-serif; margin: 2rem; background: #111318; color: #f3f4f6; }\n",
        "app.js": 'console.log("{name} ready");\n',
    },
    "java": {
        "Main.java": 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello from {name}!");\n    }\n}\n',
    },
    "c": {
        "main.c": '#include <stdio.h>\n\nint main(void) {\n    printf("Hello from {name}!\\n");\n    return 0;\n}\n',
    },
    "cpp": {
        "main.cpp": '#include <iostream>\n\nint main() {\n    std::cout << "Hello from {name}!" << std::endl;\n    return 0;\n}\n',
    },
    "javascript": {
        "index.js": 'console.log("Hello from {name}!");\n',
        "package.json": '{\n  "name": "{slug}",\n  "version": "1.0.0",\n  "main": "index.js"\n}\n',
    },
}


class CodingAgent:
    """Safe workspace-isolated coding assistant with diff previews and compiler error detection."""

    def __init__(
        self,
        workspace: WorkspaceGuard,
        permissions: PermissionManager,
        llm: LLMClient | None = None,
    ) -> None:
        self.workspace = workspace
        self.permissions = permissions
        self.llm = llm

    def list_dir(self, path: str = ".") -> dict[str, Any]:
        target = self.workspace.resolve_safe(path)
        self.permissions.check_permission("coding", "list_dir", {"path": str(target)})
        if not target.exists():
            return {"path": str(target), "entries": []}
        entries = []
        for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            entries.append(
                {
                    "name": child.name,
                    "path": str(child),
                    "is_dir": child.is_dir(),
                    "size": child.stat().st_size if child.is_file() else 0,
                }
            )
        return {"path": str(target), "entries": entries}

    def read_file(self, path: str, max_chars: int = 20000) -> dict[str, Any]:
        target = self.workspace.resolve_safe(path)
        self.permissions.check_permission("coding", "read_file", {"path": str(target)})
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {target}")
        content = target.read_text(encoding="utf-8", errors="replace")
        return {"path": str(target), "content": content[:max_chars], "truncated": len(content) > max_chars}

    def preview_diff(self, path: str, new_content: str) -> str:
        target = self.workspace.resolve_safe(path)
        old_lines = target.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if target.exists() else []
        new_lines = new_content.splitlines(keepends=True)
        diff = difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{target.name}", tofile=f"b/{target.name}")
        return "".join(diff)

    def write_file(self, path: str, content: str, *, confirm_overwrite: bool = False) -> dict[str, Any]:
        target = self.workspace.resolve_safe(path)
        existed = target.exists()
        diff_text = self.preview_diff(str(target), content) if existed else ""
        if existed and confirm_overwrite and self.permissions.require_confirmations:
            self.permissions.check_permission(
                "coding",
                "delete_file" if not content else "write_file",
                {"path": str(target), "diff_lines": len(diff_text.splitlines())},
                description=f"Overwrite '{target.name}'?\n\n{diff_text[:1200]}",
            )
        else:
            self.permissions.check_permission("coding", "write_file", {"path": str(target), "bytes": len(content)})

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {"path": str(target), "bytes": len(content), "overwrote": existed, "diff": diff_text[:3000]}

    def delete_file(self, path: str) -> dict[str, Any]:
        target = self.workspace.resolve_safe(path)
        self.permissions.check_permission(
            "coding",
            "delete_file",
            {"path": str(target)},
            description=f"Permanently delete file '{target}'?",
        )
        if not target.exists():
            return {"ok": False, "message": f"File not found: {target}"}
        target.unlink()
        return {"ok": True, "deleted": str(target)}

    def create_project(self, name: str, template: str = "python") -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip()).strip("-")
        if not clean:
            raise ValueError("Project name cannot be empty.")
        tmpl_key = template.strip().lower()
        files = _TEMPLATES.get(tmpl_key)
        if not files:
            raise ValueError(f"Unsupported template '{template}'. Choose from: {', '.join(_TEMPLATES)}")

        project_dir = self.workspace.resolve_safe(clean)
        project_dir.mkdir(parents=True, exist_ok=True)
        created: list[str] = []
        for rel, body in files.items():
            rendered = body.format(name=name.strip(), slug=clean.lower())
            out = self.workspace.resolve_safe(project_dir / rel)
            out.write_text(rendered, encoding="utf-8")
            created.append(str(out))
        return {"project_dir": str(project_dir), "template": tmpl_key, "files": created}

    def run_command(self, command: str, cwd: str = ".", timeout_sec: int = 60) -> dict[str, Any]:
        work_dir = self.workspace.resolve_safe(cwd)
        risk = self.permissions.assess_command(command)
        self.permissions.check_permission(
            "coding",
            "run_command",
            {"command": command, "cwd": str(work_dir)},
            description=f"Execute terminal command (risk={risk.value}):\n{command}\nin {work_dir}",
        )
        work_dir.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            command,
            cwd=str(work_dir),
            shell=True,
            capture_output=True,
            text=True,
            timeout=max(1, timeout_sec),
        )
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        errors = self.detect_errors(combined)
        return {
            "command": command,
            "cwd": str(work_dir),
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-8000:],
            "stderr": (proc.stderr or "")[-8000:],
            "detected_errors": errors,
        }

    def install_dependency(self, package: str, manager: str = "pip") -> dict[str, Any]:
        pkg = package.strip()
        if not pkg or not re.match(r"^[a-zA-Z0-9._\-\[\]>=<, ~]+$", pkg):
            raise ValueError(f"Invalid package specification: '{package}'")
        cmd = f"pip install {pkg}" if manager == "pip" else f"npm install {pkg}"
        self.permissions.check_permission(
            "coding",
            "install_package",
            {"package": pkg, "manager": manager},
            description=f"Install dependency using: {cmd}",
        )
        return self.run_command(cmd)

    def run_tests(self, cwd: str = ".") -> dict[str, Any]:
        return self.run_command("pytest -v", cwd=cwd, timeout_sec=120)

    @staticmethod
    def detect_errors(output: str) -> list[dict[str, str]]:
        """Parse common compiler/runtime errors from Python, C/C++, Java, and JS output."""
        findings: list[dict[str, str]] = []
        patterns = [
            ("python_traceback", r"(SyntaxError|NameError|TypeError|ValueError|ImportError|ModuleNotFoundError|AttributeError|ZeroDivisionError|KeyError|IndexError|RuntimeError): .+"),
            ("python_line", r'File "([^"]+)", line (\d+)'),
            ("c_cpp_error", r"^(.+):(\d+):(\d+): (?:fatal )?error: (.+)$"),
            ("java_error", r"^(.+\.java):(\d+): error: (.+)$"),
            ("js_error", r"(ReferenceError|SyntaxError|TypeError): .+"),
        ]
        for line in output.splitlines():
            for kind, pat in patterns:
                if re.search(pat, line):
                    findings.append({"kind": kind, "line": line.strip()[:300]})
                    break
            if len(findings) >= 25:
                break
        return findings

    async def generate_code(self, instruction: str, language: str = "python") -> str:
        if not self.llm:
            raise RuntimeError("No LLM client configured for code generation.")
        system = (
            f"You are an expert {language} engineer. Return clean, well-structured, runnable code "
            "with concise inline comments where helpful."
        )
        return await self.llm.chat(
            [{"role": "user", "content": instruction}],
            system_prompt=system,
            temperature=0.2,
        )
