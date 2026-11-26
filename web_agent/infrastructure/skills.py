"""Project-local skill catalog and bounded, traceable reference loading."""

import hashlib
from pathlib import Path
import re
import yaml

from ..domain import UserError


class SkillCatalog:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.entries = {}
        for path in sorted(self.root.glob("*/SKILL.md")):
            text = path.read_text(encoding="utf-8")
            match = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
            if not match:
                raise ValueError(f"Invalid skill metadata: {path.name}")
            fields = yaml.safe_load(match[1])
            if not isinstance(fields,dict): raise ValueError("Invalid skill metadata")
            name, description = str(fields.get("name", "")).strip(), str(fields.get("description", "")).strip()
            if name != path.parent.name or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or not description:
                raise ValueError(f"Invalid skill: {path.parent.name}")
            self.entries[name] = {"id": name, "description": description}

    def validate(self, skill_id):
        if not isinstance(skill_id, str) or skill_id and skill_id not in self.entries:
            raise UserError("unsupportedSkill")
        return skill_id

    def choices(self):
        return list(self.entries.values())

    def resources(self, skill_id):
        self.validate(skill_id)
        if not skill_id:
            return []
        folder = (self.root / skill_id).resolve()
        result = []
        for path in sorted((folder / "references").glob("*.md")):
            if not path.resolve().is_relative_to(folder):
                continue
            heading = next((line.lstrip("# ") for line in path.read_text(encoding="utf-8").splitlines()
                            if line.startswith("# ")), path.stem)
            result.append({"path": path.relative_to(folder).as_posix(), "description": heading})
        return result

    def routing_catalog(self):
        return [{**entry, "resources": self.resources(entry["id"])} for entry in self.choices()]

    def validate_references(self, skill_id, references):
        self.validate(skill_id)
        allowed = {item["path"] for item in self.resources(skill_id)}
        if (not isinstance(references, list) or len(references) > len(allowed)
                or any(not isinstance(item, str) or item not in allowed for item in references)
                or len(references) != len(set(references))):
            raise UserError("unsupportedSkill")
        return references

    def load(self, skill_id, question="", history=None, *, references=None):
        self.validate(skill_id)
        if not skill_id:
            return "", {"id": "", "files": []}
        # Manual activation loads this small skill's references; auto mode loads the model's selection.
        references = [item["path"] for item in self.resources(skill_id)] if references is None else references
        self.validate_references(skill_id, references)
        files = ["SKILL.md", *references]
        sections, records = [], []
        folder = (self.root / skill_id).resolve()
        for relative in files:
            path = (folder / relative).resolve()
            if not path.is_relative_to(folder):
                raise UserError("unsupportedSkill")
            text = path.read_text(encoding="utf-8")
            records.append({"path": relative, "sha256": hashlib.sha256(text.encode()).hexdigest()})
            sections.append(f"### {relative}\n{text}")
        instructions = (f"当前启用技能：{skill_id}。按下列技能说明响应当前任务。"
                        "历史回答中的其他角色仅作为对话记录，不延续其角色指令。\n"
                        "宿主支持对话与附件；记忆状态以本轮系统说明为准。未提供外部检索、脚本执行或对外发送工具。"
                        "下面已加载所列参考文件；其余文件本轮不可读取，按已有内容完成可完成的部分。\n\n"
                        + "\n\n".join(sections))
        return instructions, {"id": skill_id, "files": records,
                              "version": hashlib.sha256(instructions.encode()).hexdigest()}
