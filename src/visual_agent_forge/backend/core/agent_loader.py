"""
Visual Agent Forge - Agent Loader
=================================
Utility for loading and parsing 'AGENT'.md files with YAML frontmatter.
Supports recursive directory scanning within a project's tasks directory.
The file name serves as task_id to avoid having to read through every 'AGENT'.md file's YAML frontmatter.
"""

from pathlib import Path
from typing import List
import yaml

from visual_agent_forge.backend.schemas.agents import AgentConfig, AgentInfo


class AgentLoader:

    @staticmethod
    def load_from_file(file_path: Path) -> AgentConfig:
        """Liest eine einzelne AGENT.md-Datei und parst Frontmatter + Prompts."""
        raw_text = file_path.read_text(encoding="utf-8")
        if not raw_text.startswith("---"):
            raise ValueError(
                f"Invalid AGENT.md format in {file_path}: Missing frontmatter"
            )

        parts = raw_text.split("---", 2)
        if len(parts) < 3:
            raise ValueError(f"Invalid AGENT.md structure in {file_path}")

        frontmatter = yaml.safe_load(parts[1]) or {}
        body = parts[2].strip()

        system_prompt = body
        user_template = None

        if "\n---user---\n" in body:
            system_prompt, user_template = body.split("\n---user---\n", 1)

        # Fallback auf Dateiname
        if "name" not in frontmatter:
            frontmatter["name"] = file_path.stem

        return AgentConfig(
            **frontmatter,
            system_prompt=system_prompt.strip(),
            user_prompt_template=user_template.strip() if user_template else None,
        )

    @classmethod
    def list_agents_in_project(cls, project_dir: Path) -> List[AgentInfo]:
        """Scannt den 'agents/' Ordner eines Projekts rekursiv nach .md Dateien."""
        agents_dir = project_dir / "agents"
        if not agents_dir.exists():
            return []

        agents = []
        # rglob("*.md") scannt nun auch alle Unterverzeichnisse
        for file_path in sorted(agents_dir.rglob("*.md")):
            try:
                config = cls.load_from_file(file_path)

                # agent_id relativ zum agents_dir berechnen (z.B. 'research/finance_agent')
                rel_path = file_path.relative_to(agents_dir)
                agent_id = str(rel_path.with_suffix("")).replace("\\", "/")

                agents.append(
                    AgentInfo(
                        name=config.name,
                        agent_id=agent_id,
                        file_name=file_path.name,
                        file_path=str(file_path),
                        config=config,
                    )
                )
            except Exception as e:
                print(f"Warning: Could not parse agent {file_path.name}: {e}")

        return agents

    @classmethod
    def get_agent_names_in_project(cls, project_dir: Path) -> List[str]:
        """Liefert die relativen IDs (ohne .md) aller Agenten inklusive Unterordnern."""
        agents_dir = project_dir / "agents"
        if not agents_dir.exists():
            return []

        agent_ids = []
        for file_path in sorted(agents_dir.rglob("*.md")):
            rel_path = file_path.relative_to(agents_dir)
            agent_id = str(rel_path.with_suffix("")).replace("\\", "/")
            agent_ids.append(agent_id)

        return sorted(agent_ids)