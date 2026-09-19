from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.ocr_service import ocr_service

MAX_FILE_SIZE_MB = 20
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


@ollama_tool(
    name="ocr_image_file",
    description=(
        "Use this tool whenever the user asks to read, extract text from, or analyze an image file "
        "(e.g., screenshots, UI mockups, diagrams, receipts, or scanned documents). "
        "It processes local images (.png, .jpg, .jpeg, .bmp, .webp) relative to the active work or knowledge directory."
    )
)
def ocr_image_file(
    file_path: Annotated[
        str,
        Field(description="The image filename (e.g., 'screenshot.png') or relative path within work or knowledge directory.")
    ],
    _project: ProjectContext
) -> str:
    """Reads and extracts text from an image file using ONNX RapidOCR with security checks."""

    # 1. Resolve project directories

    raw_work_dir = _project.workbench_dir
    raw_knowledge_dir = _project.knowledge_dir

    work_dir = Path(raw_work_dir).resolve()
    knowledge_dir = Path(raw_knowledge_dir).resolve()

    try:
        input_path = Path(file_path)

        # 2. Path Resolution: Relative to work_dir OR knowledge_dir
        if input_path.is_absolute():
            path = input_path.resolve()
        else:
            candidate_work = (work_dir / input_path).resolve()
            candidate_knowledge = (knowledge_dir / input_path).resolve()

            if candidate_work.exists():
                path = candidate_work
            elif candidate_knowledge.exists():
                path = candidate_knowledge
            else:
                path = candidate_work

        # 3. Security Check: Path MUST reside within work_dir OR knowledge_dir
        if not path.is_relative_to(work_dir) and not path.is_relative_to(knowledge_dir):
            return f"Security Error: Access denied. File '{path}' is outside permitted directories."

        if not path.exists():
            return f"Error: File not found. Searched at '{work_dir / input_path}' and '{knowledge_dir / input_path}'."

        ext = path.suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            return f"Error: Unsupported format '{ext}'. Allowed image extensions: {', '.join(sorted(ALLOWED_EXTENSIONS))}."

        # 4. File Size Verification
        file_size_mb = path.stat().st_size / (1024 * 1024)
        if file_size_mb > MAX_FILE_SIZE_MB:
            return f"Error: Image size ({file_size_mb:.1f} MB) exceeds maximum allowed limit of {MAX_FILE_SIZE_MB} MB."

        # 5. Perform OCR Extraction
        extracted_text = ocr_service.extract_text_from_image(path)

        if not extracted_text or not extracted_text.strip():
            return (
                f"Successfully processed image '{path.name}', but no readable text was detected.\n"
                f"• Location: {path}\n"
                f"• Size: {file_size_mb:.2f} MB"
            )

        return (
            f"Successfully extracted text from image: '{path.name}'\n"
            f"• File Location: {path}\n"
            f"• File Size: {file_size_mb:.2f} MB\n\n"
            f"📝 Extracted Content:\n"
            f"{extracted_text.strip()}"
        )

    except Exception as e:
        return f"Error processing image file '{file_path}': {e!s}"